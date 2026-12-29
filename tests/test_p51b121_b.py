"""P51B121-B: fresh chat/voice sweep twins + hijacks.

Probe (120 phrases, Hinglish + English, uncle/aunty
vocative and mixed please/dost/yaar+uncle/aunty tails,
new everyday nouns) found 3 of 96 intended answered
(all with uncle/aunty polluting reminder/alarm/case
titles), 16 hijacks (note/reminder bookmark/flag/mute/
attach/link/comment/approve/reject/encrypt/compress
saved as creates; root guards extended both grammars),
and every other uncle/aunty-tail twin falling through
(uncle/aunty is polite filler like didi/bhaiya/dost/
bhai/yaar/sir/madam; root tail strip + title strip).
Rest were fresh money-noun twins. After fix 96/120;
the remaining 24 are blocked below. Phrases checked
0-duplicate against b108-b120 B test strings.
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

ANSWERED = ['zumba class 1300 mahina 6 mahine kul kitna uncle', 'piano class 2200 mahina 5 mahine kul kitna aunty', 'guitar class 1800 mahina 7 mahine kul kitna please uncle', 'violin class 2600 mahina 4 mahine kul kitna aunty please', 'tabla class 1000 mahina 9 mahine kul kitna uncle', 'harmonium class 1500 mahina 8 mahine kul kitna aunty', 'flute class 900 mahina 10 mahine kul kitna dost uncle', 'singing class 1700 mahina 6 mahine kul kitna yaar aunty', 'vada wala 350 roz 18 din kul kitna uncle', 'uttapam wala 450 roz 12 din kul kitna hua aunty', 'dhokla wala 300 roz 20 din kul kitna uncle', 'kachori wala 400 roz 15 din kul kitna dena aunty', 'falooda wala 600 roz 7 din kul kitna uncle', 'rabri wala 800 roz 6 din kul kitna aunty', 'coffee wala 500 roz 14 din kul kitna dena please uncle', 'lohar 700 ghanta 5 ghante kul kitna uncle', 'sonar 850 ghanta 4 ghante kul kitna aunty', 'kumhar 550 ghanta 8 ghante kul kitna uncle', 'mochi 400 ghanta 9 ghante kul kitna aunty', 'handkerchief 60 ka 7 handkerchief kul kitna uncle', 'towel 250 ka 4 towel kul kitna aunty', 'bedsheet 900 ka 3 bedsheet kul kitna uncle', 'bucket 320 ka 5 bucket kul kitna aunty', 'spoon 40 ka 12 spoon kul kitna please uncle', 'mirror 650 ka 2 mirror kul kitna aunty', 'comb 30 ka 10 comb kul kitna uncle', 'soap 45 ka 8 soap kul kitna aunty', 'keychain 120 ka 6 keychain kul kitna uncle', 'mausami 180 dozen 2 dozen kul kitna aunty', 'jamun 240 dozen 3 dozen kul kitna uncle', 'phalsa 200 dozen 2 dozen kul kitna aunty', 'tinda 55 kilo 4 kilo kul kitna hua uncle', 'parwal 70 kilo 3 kilo kul kitna aunty', 'kundru 60 kilo 5 kilo kul kitna dena uncle', 'chaulai 35 kilo 6 kilo kul kitna aunty', 'bathua 40 kilo 4 kilo kul kitna uncle', 'shalgam 45 kilo 5 kilo kul kitna aunty', 'chaas 50 litre 6 litre kul kitna uncle', 'sattu sharbat 70 litre 4 litre kul kitna aunty', 'kokum sharbat 90 litre 3 litre kul kitna uncle', 'jaljeera 60 litre 5 litre kul kitna aunty', 'ulip 4000 mahina saal kul kitna uncle', 'annuity 5000 mahina saal kul kitna aunty', 'tram bhada 40 aana jaana kul kitna uncle', 'monorail bhada 80 aana jaana kul kitna aunty', 'gondola bhada 600 aana jaana kul kitna please uncle', 'kitty party kharcha 8400 7 dost barabar hissa kitna aunty', 'alumni meet kharcha 12000 10 dost barabar hissa kitna uncle', 'potluck kharcha 5400 6 dost barabar hissa kitna aunty', 'sneakers 2400 discount 25 percent dena kitna uncle', 'backpack 1600 discount 20 percent dena kitna aunty', 'handbag 2800 discount 35 percent dena kitna uncle', 'loafers 1900 par 30 percent chhoot ke baad kitna aunty', 'suitcase 4500 par 40 percent chhoot ke baad kitna uncle', 'microwave 14000 7 mahine kist har mahina kitna aunty', 'chimney 18000 9 mahine kist har mahina kitna uncle', 'wardrobe 36000 12 mahine emi mahina kitna padega aunty', 'bookshelf 15000 5 mahine emi mahina kitna padega uncle', 'pickup petrol 50 litre 450 km chali mileage kitna aunty', 'hatchback petrol 35 litre 525 km chali mileage kitna uncle', 'admission fees 6000 saal mahina hisaab kitna aunty', 'laboratory fees 3600 saal mahina hisaab kitna uncle', '72 aur 48 ka mahattam samapvartak kitna hai aunty', '18 aur 27 ka laghuttam samapvartya kitna hai uncle', '89 abhajya sankhya hai kya batao aunty', 'marks 630 kul 900 percent kitna bana batao uncle', 'trikon ke kon 55 65 teesra kon kitna hoga aunty', '35 percent 1200 ka kitna hoga batao uncle', '1 se 40 tak jod kitna hoga aunty', 'vritt paridhi trijya 10 kitni hogi batao uncle', 'average nikalo 12 18 24 ka aunty', '1024 ka vargmool kitna hai batao uncle', '19 ka varg kitna hota hai batao aunty', '6 ka ghan kitna hota hai batao uncle', 'parso date kya hogi aunty', 'aaj din kya hai batao uncle', 'abhi time kitna hai aunty', 'saal me kitne hafte hote hain uncle', '540 minute kitne ghante hue batao aunty', '105 din kitne hafte hue batao uncle', '30 inch cm mein kitna hoga batao aunty', '4 ton kilo mein kitna hota hai uncle', '750 ml litre mein kitna hoga batao aunty', '9 dozen kitne piece hote hain uncle', 'alarm lagao subah 7 baje uthna hai aunty', 'timer lagao 25 minute padhai ke liye uncle', 'yaad dilao kal sham dawai leni hai aunty', 'sikka uchhalo batao uncle', 'namaste kaise ho aunty', 'tumhara naam kya hai batao uncle', 'awaz kam karo jaldi aunty', 'mic band karo jaldi uncle', 'theme badlo dark karo jaldi aunty', 'bolna shuru karo jaldi uncle', 'shabd ulta karo sangam ka aunty', 'bada akshar mein likho bharat uncle']

BLOCKED = ['note wala note bookmark karo sangam', 'note wala note flag karo sangam', 'note wala note mute karo sangam', 'note wala note attach karo sangam', 'note wala note link karo sangam', 'note wala note comment karo sangam', 'note wala note approve karo sangam', 'note wala note reject karo sangam', 'note wala note encrypt karo sangam', 'note wala note compress karo sangam', 'reminder wala reminder bookmark karo sangam', 'reminder wala reminder flag karo sangam', 'reminder wala reminder mute karo sangam', 'reminder wala reminder attach karo sangam', 'reminder wala reminder link karo sangam', 'reminder wala reminder comment karo sangam', 'aaj lohe ka daam kitna hai sangam', 'kal barf padegi kya sangam', 'ghutna dard hai konsi dawa lu sangam', 'viva me kya bolu sangam', 'ek sher likho sangam', 'ek surahi paani kitne litre hota hai', 'mere coat ki jeb me kitne paise hain sangam', 'explain electricity sangam']



def test_answered_twins():
    for text in ANSWERED:
        assert p(text) is not None, text


def test_blocked_create_nothing():
    for text in BLOCKED:
        assert p(text) is None, text


def test_root_fixes_and_controls():
    assert p("zumba class 1300 mahina 6 mahine kul kitna uncle") == {
        "command": "calculate", "expression": "(1300)*(6)"}
    assert p("kitty party kharcha 8400 7 dost barabar hissa kitna aunty") == {
        "command": "divided_among", "amount": 8400.0, "people": 7}
    # Mixed filler tails answer in any order.
    assert p("guitar class 1800 mahina 7 mahine kul kitna please uncle")
    assert p("violin class 2600 mahina 4 mahine kul kitna aunty please")
    # Vocative tail is filler, not title/text content.
    assert p("yaad dilao kal sham dawai leni hai aunty")["title"] == \
        "dawai leni hai"
    assert p("alarm lagao subah 7 baje uthna hai aunty")["title"] == "uthna"
    assert p("bada akshar mein likho bharat uncle")["text"] == "bharat"
    # ...but uncle/aunty named as the word to write is content.
    assert p("bada akshar mein likho uncle please")["text"] == "uncle"
    assert p("bada akshar mein likho aunty please")["text"] == "aunty"
    # Date/voice jaldi/batao twins.
    assert p("aaj din kya hai batao uncle") == {"command": "date"}
    assert p("bolna shuru karo jaldi uncle") == {
        "command": "spoken_replies", "value": True}
    # Real creates still work (controls), incl. bookmark
    # as ordinary note text and uncle/aunty as people.
    assert p("note karo bookmark karna hai")["command"] == "note"
    assert p("note karo uncle ko phone karna hai")["command"] == "note"
    assert p("note karo aunty ko file bhejna hai")["command"] == "note"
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
    cases = ANSWERED + ["explain electricity sangam"]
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
