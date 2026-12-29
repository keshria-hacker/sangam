"""P51B123-B: fresh chat/voice sweep twins + hijacks.

Retry of blocked 122-B. Probe (120 phrases, Hinglish +
English, mama/mami vocative and mixed please/dost/
yaar+mama/mami tails, new everyday nouns) found 3 of
96 intended answered (all with mama/mami polluting
reminder/alarm/case titles), 16 hijacks (note/reminder
decrypt/unzip/scan/sign/verify/preview/clone/label/
categorize/prioritize saved as creates; root guards
extended both grammars), and every other mama/mami-
tail twin falling through (mama/mami is polite filler
like uncle/aunty/didi/bhaiya/dost/bhai/yaar/sir/madam;
root tail strip + title strip). Rest were fresh
money-noun twins. After fix 96/120; the remaining 24
are blocked below. Phrases checked 0-duplicate against
b108-b121 B test strings (seven first-draft blocked
phrases that duplicated earlier B strings were swapped
for fresh equivalents before the fix).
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

ANSWERED = ['coding class 2500 mahina 6 mahine kul kitna mama', 'robotics class 3200 mahina 4 mahine kul kitna mami', 'calligraphy class 1400 mahina 5 mahine kul kitna please mama', 'origami class 1100 mahina 8 mahine kul kitna mami please', 'pottery class 2000 mahina 7 mahine kul kitna mama', 'baking class 2800 mahina 3 mahine kul kitna mami', 'embroidery class 1600 mahina 9 mahine kul kitna dost mama', 'crochet class 1200 mahina 10 mahine kul kitna yaar mami', 'paratha wala 420 roz 15 din kul kitna mama', 'bhature wala 520 roz 11 din kul kitna hua mami', 'biryani wala 900 roz 9 din kul kitna mama', 'kebab wala 750 roz 8 din kul kitna dena mami', 'tikka wala 680 roz 13 din kul kitna mama', 'litti wala 380 roz 16 din kul kitna mami', 'chole wala 460 roz 14 din kul kitna dena please mama', 'mali 450 ghanta 6 ghante kul kitna mama', 'halwai 650 ghanta 5 ghante kul kitna mami', 'rangsaaz 800 ghanta 4 ghante kul kitna mama', 'baghban 500 ghanta 7 ghante kul kitna mami', 'ruler 35 ka 8 ruler kul kitna mama', 'scissors 180 ka 3 scissors kul kitna mami', 'calculator 550 ka 2 calculator kul kitna mama', 'protractor 45 ka 6 protractor kul kitna mami', 'duster 25 ka 12 duster kul kitna please mama', 'chalkbox 90 ka 5 chalkbox kul kitna mami', 'inkpot 70 ka 4 inkpot kul kitna mama', 'clipboard 220 ka 3 clipboard kul kitna mami', 'waterbottle 340 ka 4 waterbottle kul kitna mama', 'amrud 160 dozen 3 dozen kul kitna mami', 'narangi 220 dozen 2 dozen kul kitna mama', 'seetaphal 300 dozen 2 dozen kul kitna mami', 'jimikand 65 kilo 3 kilo kul kitna hua mama', 'kathal 80 kilo 4 kilo kul kitna mami', 'sahjan 90 kilo 2 kilo kul kitna dena mama', 'gwar 75 kilo 5 kilo kul kitna mami', 'arbi 60 kilo 6 kilo kul kitna mama', 'surajmukhi beej 140 kilo 2 kilo kul kitna mami', 'thandai 120 litre 3 litre kul kitna mama', 'aamras 200 litre 2 litre kul kitna mami', 'bel sharbat 80 litre 5 litre kul kitna mama', 'khus sharbat 95 litre 4 litre kul kitna mami', 'pension 9000 mahina saal kul kitna mama', 'chanda 700 mahina saal kul kitna mami', 'tempo bhada 60 aana jaana kul kitna mama', 'ferry bhada 250 aana jaana kul kitna mami', 'houseboat bhada 1500 aana jaana kul kitna please mama', 'sangeet kharcha 15000 12 dost barabar hissa kitna mami', 'mehndi kharcha 9000 9 dost barabar hissa kitna mama', 'haldi kharcha 6600 6 dost barabar hissa kitna mami', 'blazer 3500 discount 30 percent dena kitna mama', 'overcoat 4200 discount 25 percent dena kitna mami', 'lehenga 8000 discount 20 percent dena kitna mama', 'trouser 1500 par 35 percent chhoot ke baad kitna mami', 'cardigan 1800 par 15 percent chhoot ke baad kitna mama', 'dishwasher 28000 8 mahine kist har mahina kitna mami', 'airfryer 12000 6 mahine kist har mahina kitna mama', 'recliner 24000 12 mahine emi mahina kitna padega mami', 'dresser 18000 9 mahine emi mahina kitna padega mama', 'moped petrol 20 litre 900 km chali mileage kitna mami', 'van petrol 60 litre 720 km chali mileage kitna mama', 'transport fees 8400 saal mahina hisaab kitna mami', 'canteen fees 4800 saal mahina hisaab kitna mama', '84 aur 56 ka mahattam samapvartak kitna hai mami', '24 aur 36 ka laghuttam samapvartya kitna hai mama', '97 abhajya sankhya hai kya batao mami', 'marks 720 kul 900 percent kitna bana batao mama', 'trikon ke kon 40 70 teesra kon kitna hoga mami', '45 percent 800 ka kitna hoga batao mama', '1 se 50 tak jod kitna hoga mami', 'vritt paridhi trijya 7 kitni hogi batao mama', 'average nikalo 15 25 35 ka mami', '1296 ka vargmool kitna hai batao mama', '23 ka varg kitna hota hai batao mami', '8 ka ghan kitna hota hai batao mama', 'parso date kya hogi mami', 'aaj din kya hai batao mama', 'abhi time kitna hai mami', 'saal me kitne hafte hote hain mama', '660 minute kitne ghante hue batao mami', '126 din kitne hafte hue batao mama', '24 inch cm mein kitna hoga batao mami', '3 ton kilo mein kitna hota hai mama', '1250 ml litre mein kitna hoga batao mami', '7 dozen kitne piece hote hain mama', 'alarm lagao subah 6 baje yoga karna hai mami', 'timer lagao 40 minute revision ke liye mama', 'yaad dilao kal subah report bhejni hai mami', 'sikka uchhalo batao mama', 'namaste kaise ho mami', 'tumhara naam kya hai batao mama', 'awaz tez karo jaldi mami', 'mic chalu karo jaldi mama', 'theme badlo light karo jaldi mami', 'bolna band karo jaldi mama', 'shabd ulta karo dost ka mami', 'bada akshar mein likho delhi mama']

BLOCKED = ['note wala note decrypt karo sangam', 'note wala note unzip karo sangam', 'note wala note scan karo sangam', 'note wala note sign karo sangam', 'note wala note verify karo sangam', 'note wala note preview karo sangam', 'note wala note clone karo sangam', 'note wala note label karo sangam', 'note wala note categorize karo sangam', 'note wala note prioritize karo sangam', 'reminder wala reminder decrypt karo sangam', 'reminder wala reminder unzip karo sangam', 'reminder wala reminder scan karo sangam', 'reminder wala reminder sign karo sangam', 'reminder wala reminder verify karo sangam', 'reminder wala reminder preview karo sangam', 'aaj aluminium ka daam kitna hai sangam', 'kal olavrishti hogi kya sangam', 'aankh dard hai konsi dawa lu sangam', 'seminar me kya bolu sangam', 'ek doha likho sangam', 'ek deg paani kitne litre hota hai', 'mere almari me kitne paise hain sangam', 'explain condensation sangam']



def test_answered_twins():
    for text in ANSWERED:
        assert p(text) is not None, text


def test_blocked_create_nothing():
    for text in BLOCKED:
        assert p(text) is None, text


def test_root_fixes_and_controls():
    assert p("coding class 2500 mahina 6 mahine kul kitna mama") == {
        "command": "calculate", "expression": "(2500)*(6)"}
    assert p("sangeet kharcha 15000 12 dost barabar hissa kitna mami") == {
        "command": "divided_among", "amount": 15000.0, "people": 12}
    # Mixed filler tails answer in any order.
    assert p("calligraphy class 1400 mahina 5 mahine kul kitna please mama")
    assert p("origami class 1100 mahina 8 mahine kul kitna mami please")
    # Vocative tail is filler, not title/text content.
    assert p("yaad dilao kal subah report bhejni hai mami")["title"] == \
        "report bhejni hai"
    assert p("alarm lagao subah 6 baje yoga karna hai mami")["title"] == \
        "yoga karna"
    assert p("bada akshar mein likho delhi mama")["text"] == "delhi"
    # ...but mama/mami named as the word to write is content.
    assert p("bada akshar mein likho mama please")["text"] == "mama"
    assert p("bada akshar mein likho mami please")["text"] == "mami"
    # Date/voice jaldi/batao twins.
    assert p("aaj din kya hai batao mama") == {"command": "date"}
    assert p("bolna band karo jaldi mama") == {
        "command": "spoken_replies", "value": False}
    # Real creates still work (controls), incl. decrypt
    # as ordinary note text and mama/mami as people.
    assert p("note karo decrypt karna hai")["command"] == "note"
    assert p("note karo mama ko phone karna hai")["command"] == "note"
    assert p("note karo mami ko file bhejna hai")["command"] == "note"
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
    cases = ANSWERED + ["explain condensation sangam"]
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
