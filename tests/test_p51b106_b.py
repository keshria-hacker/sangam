"""P51B106-B: fresh chat/voice sweep twins.

Probe (~130 phrases, Hinglish + English, typed and
dictated-then-chat) found fresh money/study/date/unit/
text/timer/alarm forms falling through while their twins
answered, plus a root swallow: "bijli bill 1200 teen logo
me barabar baanto" matched the older split branch, its
amount operand failed to read, and that branch returned
None for the whole parse. Ambiguous forms stay
unanswered: cup-aata gram (density varies), tablespoon
ml (standard unstated), prose/essay asks.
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


def test_money_twins_and_split_swallow_root():
    # Root: matched-but-unreadable split amount no longer
    # swallows the whole parse.
    assert p("bijli bill 1200 teen logo me barabar baanto") == {
        "command": "divided_among", "amount": 1200.0, "people": 3}
    assert "400" in _run("bijli bill 1200 teen logo me barabar baanto")
    assert p("500 ko 4 logo me barabar baanto")["people"] == 4
    assert p("chaar logo me 1000 barabar baanto") == {
        "command": "divided_among", "amount": 1000.0, "people": 4}
    assert p("teen dost 600 ka bill barabar kitna kitna") == {
        "command": "divided_among", "amount": 600.0, "people": 3}
    assert p("kirana 850 diya 1000 ka note baki kitna milega") == {
        "command": "calculate", "expression": "(1000)-(850)"}
    assert p("salary 30000 kharcha 18000 bachat kitni") == {
        "command": "calculate", "expression": "(30000)-(18000)"}
    assert p("bank me 5000 jama 2000 nikale balance kitna") == {
        "command": "calculate", "expression": "(5000)-(2000)"}
    # Qty-kilo price, typed and dictated kg/½ parity.
    assert p("do kilo cheeni 45 rupaye kilo kul kitna") == {
        "command": "calculate", "expression": "(2)*(45)"}
    for spoken in ("do kilo cheeni 45 rupaye kilo kul kitna",
                   "paanch kilo aata 38 rupaye kilo",
                   "aadha kilo aalu 40 rupaye kilo"):
        dictated = clean_dictation(spoken)["text"]
        assert p(dictated) == p(spoken), (spoken, dictated)
    assert p("doodh 2 litre 66 rupaye litre kul kitna") == {
        "command": "calculate", "expression": "(2)*(66)"}
    assert p("mobile recharge 239 mahina saal bhar kitna") == {
        "command": "calculate", "expression": "(239)*(12)"}
    assert p("ghar kiraya 8000 mahina 6 mahine ka kitna") == {
        "command": "calculate", "expression": "(8000)*(6)"}
    assert p("school fees 2500 mahina 10 mahine kul kitni")[
        "expression"] == "(2500)*(10)"
    assert p("emi 4500 mahina 24 mahine total kitna dena hoga")[
        "expression"] == "(4500)*(24)"
    assert p("mazdoor 600 roz 15 din ki mazdoori kitni")[
        "expression"] == "(600)*(15)"
    assert p("roz 100 bachat 30 din me kitna")[
        "expression"] == "(100)*(30)"
    assert p("mahine 2000 bachat saal me kitna")[
        "expression"] == "(2000)*(12)"
    assert p("ek ghante ki fees 300 teen ghante kitna")[
        "expression"] == "(300)*(3)"
    assert p("auto kiraya 80 do baar gaya kul kitna")[
        "expression"] == "(80)*(2)"
    assert p("sabzi 320 doodh 66 kul kharcha kitna") == {
        "command": "calculate", "expression": "(320)+(66)"}
    assert p("ek pen 15 rupaye 8 pen kitne rupaye")[
        "expression"] == "(15)*(8)"
    assert p("notebook 60 ki 5 notebook total")[
        "expression"] == "(60)*(5)"
    assert p("ande 6 rupaye ek 30 ande kitne ke")[
        "expression"] == "(6)*(30)"
    assert p("kapda 250 rupaye meter 3 meter kitna")[
        "expression"] == "(250)*(3)"
    assert p("petrol 500 ka dalwaya 95 rupaye litre "
             "kitne litre aaya") == {
        "command": "calculate", "expression": "(500)/(95)"}
    assert p("mithaas 400 kilo 250 gram kitne ki") == {
        "command": "calculate",
        "expression": "((400)/(1000))*(250)"}
    assert "= 100" in _run("mithaas 400 kilo 250 gram kitne ki")
    assert p("loan 100000 par 10 percent saal ka byaj kitna") == {
        "command": "interest_calc", "kind": "simple",
        "principal": 100000.0, "rate": 10.0, "years": 1.0}
    assert p("1000 par 5 percent discount ke baad kitna dena") == {
        "command": "calculate",
        "expression": "(1000)-((5/100)*(1000))"}
    assert p("mrp 2000 par 30 percent chhoot kitni bachat") == {
        "command": "calculate", "expression": "(30/100)*(2000)"}
    assert p("500 rupaye ke 20 wale kitne note") == {
        "command": "calculate", "expression": "(500)/(20)"}


def test_study_twins():
    assert p("15 ka cube kitna") == {
        "command": "calculate", "expression": "(15)**3"}
    assert "= 3375" in _run("15 ka cube kitna")
    assert p("100 me se 37 ghato") == {
        "command": "calculate", "expression": "(100)-(37)"}
    assert p("9 ka pahada 9 tak sunao") == {
        "command": "times_table", "value": 9}
    assert "9 x 9 = 81" in _run("9 ka pahada 9 tak sunao")
    assert p("teen chauthai kitna hota hai decimal me") == {
        "command": "calculate", "expression": "(0.75)"}
    assert p("3/4 ko percent me badlo") == {
        "command": "calculate", "expression": "((3)/(4))*100"}
    assert "= 75" in _run("3/4 ko percent me badlo")
    assert p("0.75 ko fraction me badlo") == {
        "command": "simplify", "kind": "fraction", "a": 3, "b": 4}
    assert "3/4" in _run("0.75 ko fraction me badlo")
    assert p("samkon kitne degree ka hota hai") == {
        "command": "angle_kind", "value": 90.0}
    assert "right angle" in _run("samkon kitne degree ka hota hai")
    assert p("trikon ke teeno kon ka yog kitna") == {
        "command": "calculate", "expression": "(180)"}
    assert p("varg ki ek bhuja 9 parimap kitna") == {
        "command": "geometry", "kind": "perimeter_square",
        "a": 9.0, "b": None}
    assert p("vrit ki trijya 7 paridhi kitni") == {
        "command": "geometry", "kind": "circumference",
        "a": 7.0, "b": None}
    assert "43.98" in _run("vrit ki trijya 7 paridhi kitni")
    assert p("1 se 100 tak ka yog kitna") == {
        "command": "calculate",
        "expression": "((100)*((1)+(100)))/2"}
    assert "= 5050" in _run("1 se 100 tak ka yog kitna")
    assert p("pehle 10 sankhyaon ka yog") == {
        "command": "calculate", "expression": "((10)*(11))/2"}
    assert p("2x plus 4 barabar 20") == {
        "command": "calculate", "expression": "((20)-(4))/(2)"}
    assert "= 8" in _run("2x plus 4 barabar 20")
    assert p("sin 30 degree kitna") == {
        "command": "trig", "kind": "sin", "degrees": 30.0}
    assert "0.5" in _run("sin 30 degree kitna")
    assert p("cos 60 degree kitna")["kind"] == "cos"
    assert p("marks 450 me se 360 percent kitna") == {
        "command": "marks_percent", "got": 360.0, "total": 450.0}
    assert "80" in _run("marks 450 me se 360 percent kitna")


def test_date_time_unit_twins():
    assert p("is mahine me kitne din hai") == {
        "command": "month_days_current"}
    assert "days" in _run("is mahine me kitne din hai")
    assert p("2024 leap year hai ya nahi") == {
        "command": "leap_year", "year": 2024}
    assert "Yes, 2024 is a leap year" in _run(
        "2024 leap year hai ya nahi")
    assert p("meri umar 2000 me paida hua kitni") == {
        "command": "age_year", "year": 2000}
    assert p("subah 9 se shaam 5 kitne ghante") == {
        "command": "calculate", "expression": "(8)"}
    assert p("2 ghante 30 minute kul kitne minute") == {
        "command": "calculate", "expression": "((2)*60)+(30)"}
    assert p("january ke baad kaun sa mahina") == {
        "command": "cycle_next", "kind": "month",
        "value": "january"}
    assert "February" in _run("january ke baad kaun sa mahina")
    assert "Tuesday" in _run("somvaar ke baad kaun sa din")
    assert "January" in _run("december ke baad kaun sa mahina")
    assert p("100 cm meter me kitna") == {
        "command": "calculate", "expression": "(100)/100"}
    assert p("2 km meter me kitna")["expression"] == "(2)*1000"
    assert p("500 gram kg me kitna")["expression"] == "(500)/1000"
    assert p("3 litre ml me kitna")["expression"] == "(3)*1000"
    assert p("dedh litre ml me kitna")["expression"] == "(1.5)*1000"
    assert p("sava kilo gram me kitna")["expression"] == "(1.25)*1000"
    assert p("60 km per ghanta 2 ghante me kitni doori") == {
        "command": "sdt_calc", "kind": "distance",
        "a": 60.0, "b": 2.0}
    assert p("mera weight 70 kg height 170 cm bmi kitna") == {
        "command": "bmi", "weight_kg": 70.0, "height_m": 1.7}
    assert "24.2" in _run("mera weight 70 kg height 170 cm bmi kitna")
    assert p("10 feet by 12 feet kamra square feet kitna") == {
        "command": "geometry", "kind": "area_rectangle",
        "a": 10.0, "b": 12.0}


def test_text_action_timer_twins_and_blocked():
    assert p("shabd ginno mera naam abhishek hai") == {
        "command": "word_count", "text": "mera naam abhishek hai"}
    assert "4 words" in _run("shabd ginno mera naam abhishek hai")
    assert p("ultaa likho sangam") == {
        "command": "reverse_text", "text": "sangam"}
    assert "magnas" in _run("ultaa likho sangam")
    assert p("1 se 10 ke beech random number do") == {
        "command": "random_number", "lo": 1, "hi": 10}
    assert p("namaste sangam kaise ho") == {
        "command": "greeting", "kind": "status"}
    assert p("madad chahiye kya kar sakte ho") == {
        "command": "help"}
    assert p("awaz tez karo") == {"command": "os_unavailable"}
    assert p("timer lagao 10 minute ka")["timer_seconds"] == 600
    assert p("10 minute ka timer set karo")["timer_seconds"] == 600
    dictated = clean_dictation("timer lagao 10 minute ka")["text"]
    assert p(dictated)["timer_seconds"] == 600
    assert p("alarm lagao subah 5 baje") == {
        "command": "reminder", "title": "Alarm",
        "due": {"kind": "next_at", "hour": 5, "minute": 0}}
    assert p("alarm lagao kal shaam 7 baje")["due"] == {
        "kind": "day_at", "day": "tomorrow",
        "hour": 19, "minute": 0}
    # Blocked exact / prose guards stay unanswered.
    assert p("2 cup aata gram me kitna") is None
    assert p("ek tablespoon me kitne ml") is None
    assert p("petrol par nibandh likho") is None
    assert p("salary par kahani sunao") is None
    assert p("triangle par kavita likho") is None
    assert p("meri dawai ka naam kya hai") is None
    assert p("kal bazaar jaana hai soch raha hu") is None
    assert p("aalu ki sabzi kaise banaye") is None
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
        'bijli bill 1200 teen logo me barabar baanto',
        'chaar logo me 1000 barabar baanto',
        'teen dost 600 ka bill barabar kitna kitna',
        'kirana 850 diya 1000 ka note baki kitna milega',
        'salary 30000 kharcha 18000 bachat kitni',
        'bank me 5000 jama 2000 nikale balance kitna',
        'do kilo cheeni 45 rupaye kilo kul kitna',
        'doodh 2 litre 66 rupaye litre kul kitna',
        'mobile recharge 239 mahina saal bhar kitna',
        'mahine 2000 bachat saal me kitna',
        'ghar kiraya 8000 mahina 6 mahine ka kitna',
        'emi 4500 mahina 24 mahine total kitna dena hoga',
        'mazdoor 600 roz 15 din ki mazdoori kitni',
        'roz 100 bachat 30 din me kitna',
        'ek ghante ki fees 300 teen ghante kitna',
        'auto kiraya 80 do baar gaya kul kitna',
        'sabzi 320 doodh 66 kul kharcha kitna',
        'ek pen 15 rupaye 8 pen kitne rupaye',
        'notebook 60 ki 5 notebook total',
        'ande 6 rupaye ek 30 ande kitne ke',
        'kapda 250 rupaye meter 3 meter kitna',
        'petrol 500 ka dalwaya 95 rupaye litre kitne litre aaya',
        '500 rupaye ke 20 wale kitne note',
        'mithaas 400 kilo 250 gram kitne ki',
        'loan 100000 par 10 percent saal ka byaj kitna',
        '1000 par 5 percent discount ke baad kitna dena',
        'mrp 2000 par 30 percent chhoot kitni bachat',
        '15 ka cube kitna', '100 me se 37 ghato',
        '9 ka pahada 9 tak sunao',
        'teen chauthai kitna hota hai decimal me',
        '3/4 ko percent me badlo', '0.75 ko fraction me badlo',
        'samkon kitne degree ka hota hai',
        'trikon ke teeno kon ka yog kitna',
        'varg ki ek bhuja 9 parimap kitna',
        'vrit ki trijya 7 paridhi kitni',
        '10 feet by 12 feet kamra square feet kitna',
        '1 se 100 tak ka yog kitna', 'pehle 10 sankhyaon ka yog',
        '2x plus 4 barabar 20', 'sin 30 degree kitna',
        'marks 450 me se 360 percent kitna',
        'is mahine me kitne din hai',
        '2024 leap year hai ya nahi',
        'meri umar 2000 me paida hua kitni',
        'subah 9 se shaam 5 kitne ghante',
        '2 ghante 30 minute kul kitne minute',
        'january ke baad kaun sa mahina',
        'somvaar ke baad kaun sa din',
        '100 cm meter me kitna', '2 km meter me kitna',
        '500 gram kg me kitna', '3 litre ml me kitna',
        'dedh litre ml me kitna', 'sava kilo gram me kitna',
        '60 km per ghanta 2 ghante me kitni doori',
        'mera weight 70 kg height 170 cm bmi kitna',
        'shabd ginno mera naam abhishek hai',
        'ultaa likho sangam',
        '1 se 10 ke beech random number do',
        'namaste sangam kaise ho',
        'madad chahiye kya kar sakte ho', 'awaz tez karo',
        'timer lagao 10 minute ka',
        '10 minute ka timer set karo',
        'alarm lagao subah 5 baje',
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
