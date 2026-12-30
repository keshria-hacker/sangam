"""P51B118-B: fresh chat/voice sweep twins + hijacks.

Probe (120 phrases, Hinglish + English, didi vocative
and mixed please/dost/yaar+didi tails, new everyday
nouns) found 3 of 96 intended answered (all with
didi polluting reminder/alarm/case titles), 16
hijacks (note/reminder convert/translate/summarize/
schedule/snooze/postpone/forward/highlight/bold/
format saved as creates; root guards extended both
grammars), and every other didi-tail twin falling
through (didi is filler like bhaiya/dost/bhai/yaar;
root tail strip + title strip). Rest were fresh
money-noun twins. After fix 96/120; the remaining
24 are blocked below.
"""
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "mainfiles"))

from backend.instant_commands import (  # noqa: E402
    parse_instant_command as p,
)

_ROOT = Path(__file__).resolve().parents[1]

ANSWERED = ['badminton academy 1500 mahina 6 mahine kul kitna didi', 'table tennis class 900 mahina 8 mahine kul kitna didi', 'chess class 700 mahina 10 mahine kul kitna please didi', 'abacus class 1100 mahina 5 mahine kul kitna didi please', 'french class 3000 mahina 4 mahine kul kitna didi', 'german class 3200 mahina 3 mahine kul kitna didi', 'japanese class 3500 mahina 2 mahine kul kitna dost didi', 'taekwondo class 1000 mahina 9 mahine kul kitna yaar didi', 'paan wala 200 roz 25 din kul kitna didi', 'nashta wala 350 roz 12 din kul kitna hua didi', 'bartan wala 250 roz 20 din kul kitna didi', 'jhaadu wala 300 roz 15 din kul kitna dena didi', 'kapda wala 600 roz 6 din kul kitna didi', 'ration wala 900 roz 4 din kul kitna didi', 'kirana wala 750 roz 8 din kul kitna dena please didi', 'lift wala 650 ghanta 3 ghante kul kitna didi', 'ro technician 550 ghanta 2 ghante kul kitna didi', 'inverter wala 600 ghanta 4 ghante kul kitna didi', 'fridge mechanic 700 ghanta 3 ghante kul kitna didi', 'sharpener 15 ka 20 sharpener kul kitna didi', 'compass 90 ka 5 compass kul kitna didi', 'divider 70 ka 6 divider kul kitna didi', 'highlighter 60 ka 9 highlighter kul kitna didi', 'crayon 120 ka 4 crayon kul kitna didi', 'sketch pen 25 ka 24 sketch pen kul kitna didi', 'chart paper 20 ka 30 chart paper kul kitna didi', 'thermocol 80 ka 7 thermocol kul kitna please didi', 'fevicol 55 ka 8 fevicol kul kitna didi', 'postcard 10 ka 40 postcard kul kitna didi', 'anar 240 dozen 2 dozen kul kitna didi', 'lichi 300 dozen 3 dozen kul kitna didi', 'gulab 180 dozen 5 dozen kul kitna didi', 'karela 70 kilo 3 kilo kul kitna hua didi', 'lauki 45 kilo 4 kilo kul kitna didi', 'turai 65 kilo 2 kilo kul kitna dena didi', 'arbi 90 kilo 3 kilo kul kitna didi', 'mooli 35 kilo 6 kilo kul kitna didi', 'shimla mirch 120 kilo 2 kilo kul kitna didi', 'badam tel 900 litre 2 litre kul kitna didi', 'alsi tel 350 litre 3 litre kul kitna didi', 'olive oil 800 litre 2 litre kul kitna didi', 'mitti tel 110 litre 10 litre kul kitna didi', 'nps 8000 mahina saal kul kitna didi', 'ferry bhada 250 aana jaana kul kitna didi', 'jeep bhada 900 aana jaana kul kitna didi', 'flight bhada 5500 aana jaana kul kitna please didi', 'shaadi kharcha 60000 10 dost barabar hissa kitna didi', 'function kharcha 15000 5 dost barabar hissa kitna didi', 'outing kharcha 4200 7 dost barabar hissa kitna didi', 'lehenga 12000 discount 35 percent dena kitna didi', 'blazer 6000 discount 25 percent dena kitna didi', 'coat 4500 discount 20 percent dena kitna didi', 'dupatta 900 par 30 percent chhoot ke baad kitna didi', 'shawl 1500 par 40 percent chhoot ke baad kitna didi', 'inverter 28000 14 mahine kist har mahina kitna didi', 'generator 60000 20 mahine kist har mahina kitna didi', 'tablet 36000 12 mahine emi mahina kitna padega didi', 'camera 54000 18 mahine emi mahina kitna padega didi', 'jeep petrol 25 litre 300 km chali mileage kitna didi', 'van petrol 30 litre 360 km chali mileage kitna didi', 'mess fees 36000 saal mahina hisaab kitna didi', 'transport fees 24000 saal mahina hisaab kitna didi', '96 aur 72 ka mahattam samapvartak kitna hai didi', '18 aur 30 ka laghuttam samapvartya kitna hai didi', '73 abhajya sankhya hai kya batao didi', 'marks 420 kul 600 percent kitna bana batao didi', 'trikon ke kon 50 60 teesra kon kitna hoga didi', '35 percent 900 ka kitna hoga batao didi', '1 se 60 tak jod kitna hoga didi', 'vritt paridhi trijya 14 kitni hogi batao didi', 'average nikalo 20 30 40 ka didi', '625 ka vargmool kitna hai batao didi', '18 ka varg kitna hota hai batao didi', '5 ka ghan kitna hota hai batao didi', 'kal date kya hogi didi', 'aaj tarikh kya hai batao didi', 'abhi samay kitna hai didi', 'saal me kitne mahine hote hain didi', '420 minute kitne ghante hue batao didi', '84 din kitne hafte hue batao didi', '15 inch cm mein kitna hoga batao didi', '3 ton kilo mein kitna hota hai didi', '750 ml litre mein kitna hoga batao didi', '8 dozen kitne piece hote hain didi', 'alarm lagao subah 5 baje uthna hai didi', 'timer lagao 20 minute chai ke liye didi', 'yaad dilao kal subah school jana hai didi', 'sikka uchhalo batao didi', 'namaste kaise ho didi', 'tumhara naam kya hai batao didi', 'awaz kam karo jaldi didi', 'mic band karo jaldi didi', 'theme badlo dark karo jaldi didi', 'bolna shuru karo jaldi didi', 'shabd ulta karo sangam ka didi', 'bada akshar mein likho bharat didi']

BLOCKED = ['note wala note convert karo sangam', 'note wala note translate karo sangam', 'note wala note summarize karo sangam', 'note wala note schedule karo sangam', 'note wala note snooze karo sangam', 'note wala note postpone karo sangam', 'note wala note forward karo sangam', 'note wala note highlight karo sangam', 'note wala note bold karo sangam', 'note wala note format karo sangam', 'reminder wala reminder snooze karo sangam', 'reminder wala reminder postpone karo sangam', 'reminder wala reminder schedule karo sangam', 'reminder wala reminder forward karo sangam', 'reminder wala reminder convert karo sangam', 'reminder wala reminder translate karo sangam', 'aaj heere ka daam kitna hai sangam', 'kal kohra padega kya sangam', 'sir dard hai konsi dawa lu sangam', 'presentation me kya bolu sangam', 'ek kahani likho sangam', 'ek drum paani kitne litre hota hai', 'mere purse me kitne paise hain sangam', 'explain magnetism sangam']


def test_answered_twins():
    for text in ANSWERED:
        assert p(text) is not None, text


def test_blocked_create_nothing():
    for text in BLOCKED:
        assert p(text) is None, text


def test_root_fixes_and_controls():
    assert p("badminton academy 1500 mahina 6 mahine kul kitna didi") == {
        "command": "calculate", "expression": "(1500)*(6)"}
    assert p("shaadi kharcha 60000 10 dost barabar hissa kitna didi") == {
        "command": "divided_among", "amount": 60000.0, "people": 10}
    # Mixed filler tails answer in any order.
    assert p("chess class 700 mahina 10 mahine kul kitna please didi")
    assert p("abacus class 1100 mahina 5 mahine kul kitna didi please")
    # Vocative tail is filler, not title/text content.
    assert p("yaad dilao kal subah school jana hai didi")["title"] == \
        "school jana hai"
    assert p("alarm lagao subah 5 baje uthna hai didi")["title"] == "uthna"
    assert p("bada akshar mein likho bharat didi")["text"] == "bharat"
    # ...but didi named as the word to write is content.
    assert p("bada akshar mein likho didi please")["text"] == "didi"
    # Real creates still work (controls), incl. convert
    # as ordinary note text and didi as a person.
    assert p("note karo convert karna hai")["command"] == "note"
    assert p("note karo didi ko phone karna hai")["command"] == "note"
    assert p("note karo doodh lena hai")["command"] == "note"
    assert p("reminder kal subah 7 baje dawai")["command"] == "reminder"


def test_js_candidate_parity():
    stubs = """
globalThis.localStorage = { getItem: () => null, setItem: () => {},
  removeItem: () => {} };
globalThis.window = { addEventListener() {}, location: { hostname: 'localhost', port: '8001' } };
globalThis.document = { dispatchEvent: () => {}, addEventListener: () => {},
  createElement: () => ({ set innerHTML(v) { this.value = v; }, value: '' }),
  getElementById: () => null, querySelector: () => null };
"""
    cases = ANSWERED + ["explain magnetism sangam"]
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
