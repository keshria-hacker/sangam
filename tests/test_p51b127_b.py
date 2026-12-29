"""P51B127-B: fresh chat/voice sweep twins + hijacks.

Probe (120 phrases, Hinglish + English, nana/nani
vocative and mixed please/dost/yaar+nana/nani
tails, new everyday nouns) found 3 of 96 intended
answered (all with nana/nani polluting
reminder/alarm/case titles), 16 hijacks (note/reminder
kerning/leading/tabstop/gridlines/pagenumber/
wordcount/zoom/lineheight/paragraph/table/tone/
sound/banner/badge/alert/volume saved as
creates; root guards extended both grammars), and
every other nana/nani-tail twin falling through
(nana/nani is polite filler like bua/phupha/tau/tai/
chacha/chachi/mama/mami/uncle/aunty/didi/bhaiya/
dost/bhai/yaar/sir/madam; root tail strip + title
strip). Rest were fresh money-noun twins. After fix
96/120; the remaining 24 are blocked below. Phrases
checked 0-duplicate against b108-b126 B test strings.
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

ANSWERED = ['floristry class 2000 mahina 6 mahine kul kitna nana', 'jewellery class 3500 mahina 4 mahine kul kitna nani', 'painting class 1500 mahina 8 mahine kul kitna please nana', 'sculpting class 2800 mahina 5 mahine kul kitna nani please', 'gardening class 1100 mahina 9 mahine kul kitna nana', 'carpentry class 2400 mahina 7 mahine kul kitna nani', 'plumbing class 2600 mahina 6 mahine kul kitna dost nana', 'welding class 3000 mahina 5 mahine kul kitna yaar nani', 'khandvi wala 340 roz 14 din kul kitna nana', 'muthia wala 290 roz 16 din kul kitna hua nani', 'patra wala 380 roz 12 din kul kitna nana', 'undhiyu wala 520 roz 10 din kul kitna dena nani', 'gathiya wala 310 roz 18 din kul kitna nana', 'locho wala 270 roz 15 din kul kitna nani', 'sevai wala 230 roz 20 din kul kitna dena please nana', 'roofer 950 ghanta 6 ghante kul kitna nani', 'tiler 700 ghanta 8 ghante kul kitna nana', 'rangrez 600 ghanta 7 ghante kul kitna nani', 'sunar 1200 ghanta 5 ghante kul kitna nana', 'rivet 9 ka 40 rivet kul kitna nani', 'eyelet 15 ka 28 eyelet kul kitna nana', 'thimble 45 ka 12 thimble kul kitna nani', 'bobbin 35 ka 18 bobbin kul kitna nana', 'spool 60 ka 9 spool kul kitna please nani', 'shuttle 85 ka 7 shuttle kul kitna nana', 'cushion 320 ka 6 cushion kul kitna nani', 'chalk 5 ka 50 chalk kul kitna nana', 'khajur 480 dozen 3 dozen kul kitna nani', 'aamla 180 dozen 6 dozen kul kitna nana', 'makhana 650 dozen 2 dozen kul kitna nani', 'kachri 90 kilo 5 kilo kul kitna hua nana', 'sangri 420 kilo 2 kilo kul kitna nani', 'ker 380 kilo 3 kilo kul kitna dena nani', 'tori 55 kilo 8 kilo kul kitna nana', 'parmal 65 kilo 7 kilo kul kitna nani', 'bakla 75 kilo 6 kilo kul kitna nana', 'jamun ras 240 litre 3 litre kul kitna nani', 'anar ras 360 litre 2 litre kul kitna nana', 'mausami ras 150 litre 4 litre kul kitna nani', 'sattu ras 120 litre 5 litre kul kitna nana', 'mahangai bhatta 4000 mahina saal kul kitna nani', 'yatra bhatta 3500 mahina saal kul kitna nana', 'tanga bhada 600 aana jaana kul kitna nani', 'ekka bhada 450 aana jaana kul kitna nana', 'tractor bhada 900 aana jaana kul kitna please nani', 'chhatti kharcha 15000 12 dost barabar hissa kitna nana', 'grihashanti kharcha 18000 9 dost barabar hissa kitna nani', 'satyanarayan kharcha 11000 11 dost barabar hissa kitna nana', 'angrakha 5200 discount 20 percent dena kitna nani', 'dhoti 1400 discount 15 percent dena kitna nana', 'gamchha 350 discount 10 percent dena kitna nani', 'nagra 1100 par 25 percent chhoot ke baad kitna nana', 'khadau 800 par 20 percent chhoot ke baad kitna nani', 'oven 18000 6 mahine kist har mahina kitna nana', 'toaster 4500 3 mahine kist har mahina kitna nani', 'kettle 2400 4 mahine kist har mahina kitna nana', 'takhat 21000 7 mahine emi mahina kitna padega nani', 'palang 27000 9 mahine emi mahina kitna padega nana', 'convertible petrol 45 litre 540 km chali mileage kitna nani', 'motorcycle petrol 12 litre 660 km chali mileage kitna nana', 'lab fees 7200 saal mahina hisaab kitna nani', 'bus fees 24000 saal mahina hisaab kitna nana', '72 aur 48 ka mahattam samapvartak kitna hai nani', '16 aur 24 ka laghuttam samapvartya kitna hai nana', '83 abhajya sankhya hai kya batao nani', 'marks 560 kul 700 percent kitna bana batao nana', 'trikon ke kon 35 75 teesra kon kitna hoga nani', '35 percent 2400 ka kitna hoga batao nana', '1 se 60 tak jod kitna hoga nani', 'vritt paridhi trijya 28 kitni hogi batao nana', 'average nikalo 25 35 45 ka nani', '2025 ka vargmool kitna hai batao nana', '31 ka varg kitna hota hai batao nani', '7 ka ghan kitna hota hai batao nana', 'kal date kya hogi nana', 'kal din kya hoga nani', 'abhi samay kitna hai nana', 'saal me kitne din hote hain nani', '720 minute kitne ghante hue batao nana', '105 din kitne hafte hue batao nani', '40 inch cm mein kitna hoga batao nana', '3 ton kilo mein kitna hota hai nani', '2250 ml litre mein kitna hoga batao nana', '9 dozen kitne piece hote hain nani', 'alarm lagao subah 5 baje kasrat karna hai nani', 'timer lagao 30 minute dhyaan ke liye nana', 'yaad dilao kal subah file jama karni hai nani', 'sikka uchhalo batao nana', 'namaste kaise ho nani', 'tumhara naam kya hai batao nana', 'awaz tez karo jaldi nani', 'mic chalu karo jaldi nana', 'theme badlo light karo jaldi nani', 'bolna band karo jaldi nana', 'shabd ulta karo sangam ka nani', 'bada akshar mein likho lucknow nana']

BLOCKED = ['note wala note kerning karo sangam', 'note wala note leading karo sangam', 'note wala note tabstop karo sangam', 'note wala note gridlines karo sangam', 'note wala note pagenumber karo sangam', 'note wala note wordcount karo sangam', 'note wala note zoom karo sangam', 'note wala note lineheight karo sangam', 'note wala note paragraph karo sangam', 'note wala note table karo sangam', 'reminder wala reminder tone karo sangam', 'reminder wala reminder sound karo sangam', 'reminder wala reminder banner karo sangam', 'reminder wala reminder badge karo sangam', 'reminder wala reminder alert karo sangam', 'reminder wala reminder volume karo sangam', 'aaj sona ka bhav kitna hai sangam', 'parso kohra padega kya sangam', 'kamar dard hai konsi dawai lu sangam', 'viva me pehle kya bolu sangam', 'ek kavita banao sangam', 'ek lota paani kitne litre hota hai', 'mere basta me kitne paise hain sangam', 'explain refraction sangam']


def test_answered_twins():
    for text in ANSWERED:
        assert p(text) is not None, text


def test_blocked_create_nothing():
    for text in BLOCKED:
        assert p(text) is None, text


def test_root_fixes_and_controls():
    assert p("floristry class 2000 mahina 6 mahine kul kitna nana") == {
        "command": "calculate", "expression": "(2000)*(6)"}
    assert p("chhatti kharcha 15000 12 dost barabar "
             "hissa kitna nana") == {
        "command": "divided_among", "amount": 15000.0, "people": 12}
    # Mixed filler tails answer in any order.
    assert p("painting class 1500 mahina 8 mahine kul kitna please nana")
    assert p("sculpting class 2800 mahina 5 mahine kul kitna nani please")
    # Vocative tail is filler, not title/text content.
    assert p("yaad dilao kal subah file jama karni hai nani")["title"] == \
        "file jama karni hai"
    assert p("alarm lagao subah 5 baje kasrat karna hai nani")["title"] == \
        "kasrat karna"
    assert p("bada akshar mein likho lucknow nana")["text"] == "lucknow"
    # ...but nana/nani named as the word to write is content.
    assert p("bada akshar mein likho nana please")["text"] == "nana"
    assert p("bada akshar mein likho nani please")["text"] == "nani"
    # Date/voice jaldi/batao twins.
    assert p("kal din kya hoga nani") == {"command": "date", "offset_days": 1}
    assert p("bolna band karo jaldi nana") == {
        "command": "spoken_replies", "value": False}
    # Real creates still work (controls), incl. kerning
    # as ordinary note text and nana/nani as people.
    assert p("note karo kerning karna hai")["command"] == "note"
    assert p("note karo nana ko phone karna hai")["command"] == "note"
    assert p("note karo nani ko file bhejna hai")["command"] == "note"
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
    cases = ANSWERED + ["explain refraction sangam"]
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
