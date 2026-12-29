"""P51B124-B: fresh chat/voice sweep twins + hijacks.

Probe (120 phrases, Hinglish + English, chacha/chachi
vocative and mixed please/dost/yaar+chacha/chachi
tails, new everyday nouns) found 3 of 96 intended
answered (all with chacha/chachi polluting
reminder/alarm/case titles), 16 hijacks (note/reminder
extract/watermark/redact/annotate/transcribe/
proofread/rotate/crop/resize/split/reschedule/
escalate/defer/activate/deactivate/silence saved as
creates; root guards extended both grammars), and
every other chacha/chachi-tail twin falling through
(chacha/chachi is polite filler like mama/mami/uncle/
aunty/didi/bhaiya/dost/bhai/yaar/sir/madam; root tail
strip + title strip). Rest were fresh money-noun
twins. After fix 96/120; the remaining 24 are blocked
below. Phrases checked 0-duplicate against b108-b123
B test strings (five first-draft blocked phrases that
duplicated earlier B strings were swapped for fresh
equivalents before the fix).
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

ANSWERED = ['animation class 4500 mahina 6 mahine kul kitna chacha', 'shorthand class 1800 mahina 5 mahine kul kitna chachi', 'tailoring class 2200 mahina 8 mahine kul kitna please chacha', 'driving class 6000 mahina 2 mahine kul kitna chachi please', 'stenography class 2600 mahina 7 mahine kul kitna chacha', 'beautician class 3500 mahina 4 mahine kul kitna chachi', 'makeup class 5000 mahina 3 mahine kul kitna dost chacha', 'tally class 2400 mahina 9 mahine kul kitna yaar chachi', 'chowmein wala 550 roz 12 din kul kitna chacha', 'soup wala 400 roz 14 din kul kitna hua chachi', 'manchurian wala 650 roz 10 din kul kitna chacha', 'springroll wala 480 roz 15 din kul kitna dena chachi', 'sandwich wala 520 roz 11 din kul kitna chacha', 'burger wala 700 roz 9 din kul kitna chachi', 'pizza wala 950 roz 8 din kul kitna dena please chacha', 'badhai 700 ghanta 6 ghante kul kitna chacha', 'mason 900 ghanta 5 ghante kul kitna chachi', 'tile wala 650 ghanta 7 ghante kul kitna chacha', 'shuttering wala 600 ghanta 8 ghante kul kitna chachi', 'stapler 160 ka 4 stapler kul kitna chacha', 'glue 55 ka 6 glue kul kitna chachi', 'marker 40 ka 10 marker kul kitna chacha', 'highlighter 65 ka 5 highlighter kul kitna chachi', 'sharpener 20 ka 15 sharpener kul kitna please chacha', 'geometrybox 280 ka 3 geometrybox kul kitna chachi', 'cellotape 35 ka 8 cellotape kul kitna chacha', 'sketchpen 120 ka 4 sketchpen kul kitna chachi', 'crayon 90 ka 7 crayon kul kitna chacha', 'nashpati 240 dozen 3 dozen kul kitna chachi', 'kiwi 360 dozen 2 dozen kul kitna chacha', 'anjeer 480 dozen 2 dozen kul kitna chachi', 'torai 55 kilo 4 kilo kul kitna hua chacha', 'lauki 40 kilo 5 kilo kul kitna chachi', 'karela 70 kilo 3 kilo kul kitna dena chacha', 'bhindi 65 kilo 6 kilo kul kitna chachi', 'baingan 50 kilo 7 kilo kul kitna chacha', 'nenua 60 kilo 4 kilo kul kitna chachi', 'ananas ras 140 litre 3 litre kul kitna chacha', 'santra ras 160 litre 2 litre kul kitna chachi', 'seb ras 220 litre 2 litre kul kitna chacha', 'angoor ras 200 litre 3 litre kul kitna chachi', 'buzurg bhatta 1500 mahina saal kul kitna chacha', 'kisan bhatta 2000 mahina saal kul kitna chachi', 'bailgadi bhada 400 aana jaana kul kitna chacha', 'thela bhada 300 aana jaana kul kitna chachi', 'naav bhada 500 aana jaana kul kitna please chacha', 'sagai kharcha 21000 14 dost barabar hissa kitna chachi', 'godbharai kharcha 12000 10 dost barabar hissa kitna chacha', 'mundan kharcha 8400 8 dost barabar hissa kitna chachi', 'sherwani 9500 discount 30 percent dena kitna chacha', 'saree 6500 discount 25 percent dena kitna chachi', 'ghagra 5500 discount 20 percent dena kitna chacha', 'pajama 800 par 30 percent chhoot ke baad kitna chachi', 'muffler 600 par 25 percent chhoot ke baad kitna chacha', 'washingmachine 32000 8 mahine kist har mahina kitna chachi', 'refrigerator 45000 9 mahine kist har mahina kitna chacha', 'sofa set 36000 12 mahine emi mahina kitna padega chachi', 'dining table 27000 9 mahine emi mahina kitna padega chacha', 'jeep petrol 40 litre 560 km chali mileage kitna chachi', 'suv petrol 50 litre 750 km chali mileage kitna chacha', 'sports fees 9600 saal mahina hisaab kitna chachi', 'hostel fees 60000 saal mahina hisaab kitna chacha', '96 aur 64 ka mahattam samapvartak kitna hai chachi', '18 aur 27 ka laghuttam samapvartya kitna hai chacha', '89 abhajya sankhya hai kya batao chachi', 'marks 630 kul 900 percent kitna bana batao chacha', 'trikon ke kon 50 60 teesra kon kitna hoga chachi', '35 percent 900 ka kitna hoga batao chacha', '1 se 40 tak jod kitna hoga chachi', 'vritt paridhi trijya 14 kitni hogi batao chacha', 'average nikalo 20 30 40 ka chachi', '1444 ka vargmool kitna hai batao chacha', '27 ka varg kitna hota hai batao chachi', '9 ka ghan kitna hota hai batao chacha', 'parso date kya hogi chachi', 'aaj din kya hai batao chacha', 'abhi time kitna hai chachi', 'saal me kitne hafte hote hain chacha', '540 minute kitne ghante hue batao chachi', '63 din kitne hafte hue batao chacha', '18 inch cm mein kitna hoga batao chachi', '2 ton kilo mein kitna hota hai chacha', '750 ml litre mein kitna hoga batao chachi', '5 dozen kitne piece hote hain chacha', 'alarm lagao subah 5 baje dhyaan karna hai chachi', 'timer lagao 25 minute padhai ke liye chacha', 'yaad dilao kal shaam file bhejni hai chachi', 'sikka uchhalo batao chacha', 'namaste kaise ho chachi', 'tumhara naam kya hai batao chacha', 'awaz tez karo jaldi chachi', 'mic chalu karo jaldi chacha', 'theme badlo light karo jaldi chachi', 'bolna band karo jaldi chacha', 'shabd ulta karo sangam ka chachi', 'bada akshar mein likho jaipur chacha']

BLOCKED = ['note wala note extract karo sangam', 'note wala note watermark karo sangam', 'note wala note redact karo sangam', 'note wala note annotate karo sangam', 'note wala note transcribe karo sangam', 'note wala note proofread karo sangam', 'note wala note rotate karo sangam', 'note wala note crop karo sangam', 'note wala note resize karo sangam', 'note wala note split karo sangam', 'reminder wala reminder reschedule karo sangam', 'reminder wala reminder escalate karo sangam', 'reminder wala reminder defer karo sangam', 'reminder wala reminder activate karo sangam', 'reminder wala reminder deactivate karo sangam', 'reminder wala reminder silence karo sangam', 'aaj taamba ka daam kitna hai sangam', 'parso aandhi aayegi kya sangam', 'pet dard hai konsi goli lu sangam', 'anchoring me kya bolu sangam', 'ek nazm likho sangam', 'ek kamandal paani kitne litre hota hai', 'mere drawer me kitne paise hain sangam', 'explain osmosis sangam']


def test_answered_twins():
    for text in ANSWERED:
        assert p(text) is not None, text


def test_blocked_create_nothing():
    for text in BLOCKED:
        assert p(text) is None, text


def test_root_fixes_and_controls():
    assert p("animation class 4500 mahina 6 mahine kul kitna chacha") == {
        "command": "calculate", "expression": "(4500)*(6)"}
    assert p("sagai kharcha 21000 14 dost barabar hissa kitna chachi") == {
        "command": "divided_among", "amount": 21000.0, "people": 14}
    # Mixed filler tails answer in any order.
    assert p("tailoring class 2200 mahina 8 mahine kul kitna please chacha")
    assert p("driving class 6000 mahina 2 mahine kul kitna chachi please")
    # Vocative tail is filler, not title/text content.
    assert p("yaad dilao kal shaam file bhejni hai chachi")["title"] == \
        "file bhejni hai"
    assert p("alarm lagao subah 5 baje dhyaan karna hai chachi")["title"] == \
        "dhyaan karna"
    assert p("bada akshar mein likho jaipur chacha")["text"] == "jaipur"
    # ...but chacha/chachi named as the word to write is content.
    assert p("bada akshar mein likho chacha please")["text"] == "chacha"
    assert p("bada akshar mein likho chachi please")["text"] == "chachi"
    # Date/voice jaldi/batao twins.
    assert p("aaj din kya hai batao chacha") == {"command": "date"}
    assert p("bolna band karo jaldi chacha") == {
        "command": "spoken_replies", "value": False}
    # Real creates still work (controls), incl. extract
    # as ordinary note text and chacha/chachi as people.
    assert p("note karo extract karna hai")["command"] == "note"
    assert p("note karo chacha ko phone karna hai")["command"] == "note"
    assert p("note karo chachi ko file bhejna hai")["command"] == "note"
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
    cases = ANSWERED + ["explain osmosis sangam"]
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
