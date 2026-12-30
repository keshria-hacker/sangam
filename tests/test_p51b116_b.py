"""P51B116-B: fresh chat/voice sweep twins + hijacks.

Probe (140 phrases, Hinglish + English, bhaiya vocative
and mixed please/dost/yaar+bhaiya tails, new everyday
nouns) found 5 of 116 intended answered (all with
bhaiya polluting reminder/alarm/case titles), 16
hijacks (note/reminder restore/hide/move/sort/upload/
import/sync/unpin/unarchive/kholo saved as creates;
root guards extended both grammars), and every other
bhaiya-tail twin falling through (bhaiya is filler like
dost/bhai/yaar; root tail strip + title strip). Rest
were fresh money-noun twins. After fix 116/140; the
remaining 24 are blocked below.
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

ANSWERED = ['cricket academy 1200 mahina 6 mahine kul kitna bhaiya', 'football academy 1000 mahina 8 mahine kul kitna bhaiya', 'spoken english 2500 mahina 3 mahine kul kitna please bhaiya', 'typing course 800 mahina 4 mahine kul kitna bhaiya please', 'cooking class 2000 mahina 5 mahine kul kitna bhaiya', 'photography course 4000 mahina 2 mahine kul kitna bhaiya', 'dth recharge 350 mahina 12 mahine kul kitna dost bhaiya', 'water bill 400 mahina 12 mahine kul kitna bhaiya', 'security guard 15000 mahina 3 mahine kul kitna bhaiya', 'gardener 3000 mahina 6 mahine kul kitna yaar bhaiya', 'sabziwala 300 roz 20 din kul kitna bhaiya', 'machhli wala 500 roz 8 din kul kitna hua bhaiya', 'chicken wala 400 roz 10 din kul kitna bhaiya', 'dry cleaner 250 roz 12 din kul kitna dena bhaiya', 'car wash wala 200 roz 15 din kul kitna bhaiya', 'tiles wala 900 roz 5 din kul kitna dena bhaiya', 'plaster wala 850 roz 6 din kul kitna bhaiya', 'painter 1000 roz 7 din kul kitna dena please bhaiya', 'car mechanic 600 ghanta 3 ghante kul kitna bhaiya', 'ac technician 700 ghanta 2 ghante kul kitna bhaiya', 'cctv wala 500 ghanta 4 ghante kul kitna bhaiya', 'generator wala 800 ghanta 5 ghante kul kitna bhaiya', 'pen 20 ka 25 pen kul kitna bhaiya', 'marker 50 ka 12 marker kul kitna bhaiya', 'stapler 180 ka 3 stapler kul kitna bhaiya', 'kainchi 120 ka 4 kainchi kul kitna bhaiya', 'tape 40 ka 10 tape kul kitna bhaiya', 'glue 60 ka 8 glue kul kitna bhaiya', 'folder 80 ka 15 folder kul kitna bhaiya', 'lifafa 10 ka 50 lifafa kul kitna bhaiya', 'calendar 300 ka 2 calendar kul kitna bhaiya', 'sheesha 700 ka 2 sheesha kul kitna please bhaiya', 'balti 250 ka 4 balti kul kitna bhaiya', 'jug 350 ka 3 jug kul kitna bhaiya', 'chammach 30 ka 24 chammach kul kitna bhaiya', 'katora 150 ka 8 katora kul kitna bhaiya', 'santra 180 dozen 2 dozen kul kitna bhaiya', 'mombatti 120 dozen 5 dozen kul kitna bhaiya', 'matchis 60 dozen 4 dozen kul kitna bhaiya', 'bhindi 80 kilo 3 kilo kul kitna hua bhaiya', 'baingan 60 kilo 4 kilo kul kitna bhaiya', 'gobhi 50 kilo 6 kilo kul kitna dena bhaiya', 'palak 40 kilo 5 kilo kul kitna bhaiya', 'methi 60 kilo 2 kilo kul kitna bhaiya', 'adrak 240 kilo 2 kilo kul kitna bhaiya', 'hari mirch 100 kilo 3 kilo kul kitna bhaiya', 'til tel 280 litre 2 litre kul kitna bhaiya', 'moongphali tel 220 litre 3 litre kul kitna bhaiya', 'engine oil 450 litre 4 litre kul kitna bhaiya', 'coolant 300 litre 2 litre kul kitna bhaiya', 'paint 600 litre 5 litre kul kitna bhaiya', 'shirt 1600 discount 30 percent dena kitna bhaiya', 'pant 2000 discount 20 percent dena kitna bhaiya', 'jute 3000 par 40 percent chhoot ke baad kitna bhaiya', 'sunglasses 1500 discount 50 percent dena kitna bhaiya', 'perfume 1200 par 25 percent chhoot ke baad kitna bhaiya', 'bike 90000 24 mahine kist har mahina kitna bhaiya', 'sofa 45000 10 mahine kist har mahina kitna bhaiya', 'mobile phone 24000 12 mahine emi mahina kitna padega bhaiya', 'bed 30000 12 mahine emi mahina kitna padega bhaiya', 'loan 200000 byaaj 10 percent saal byaaj kitna bhaiya', 'sip 5000 mahina saal kul kitna bhaiya', 'ppf 10000 mahina saal kul kitna bhaiya', 'movie kharcha 1800 6 dost barabar hissa kitna bhaiya', 'taxi kharcha 2400 4 dost barabar hissa kitna bhaiya', 'canteen kharcha 1200 8 dost barabar hissa kitna bhaiya', 'auto bhada 180 aana jaana kul kitna bhaiya', 'bus bhada 60 aana jaana kul kitna bhaiya', 'scooter bhada 500 aana jaana kul kitna please bhaiya', 'truck petrol 20 litre 120 km chali mileage kitna bhaiya', 'auto petrol 5 litre 150 km chali mileage kitna bhaiya', 'gym fees 12000 saal mahina hisaab kitna bhaiya', 'club fees 60000 saal mahina hisaab kitna bhaiya', '84 aur 90 ka mahattam samapvartak kitna hai bhaiya', '15 aur 25 ka laghuttam samapvartya kitna hai bhaiya', '61 abhajya sankhya hai kya batao bhaiya', 'marks 450 kul 500 percent kitna bana batao bhaiya', 'trikon ke kon 40 70 teesra kon kitna hoga bhaiya', '25 percent 800 ka kitna hoga batao bhaiya', '1 se 90 tak jod kitna hoga bhaiya', 'vritt paridhi trijya 7 kitni hogi batao bhaiya', 'varg kshetraphal bhuja 15 kitna hoga bhaiya', 'ayat kshetraphal lambai 20 chaudai 5 kitna bhaiya', 'average nikalo 15 25 35 ka bhaiya', '400 ka vargmool kitna hai batao bhaiya', '15 ka varg kitna hota hai batao bhaiya', '4 ka ghan kitna hota hai batao bhaiya', '3 ki ghaat 4 kitna hota hai batao bhaiya', 'kal date kya hogi bhaiya', 'aaj tarikh kya hai batao bhaiya', 'abhi samay kitna hai bhaiya', 'saal me kitne mahine hote hain bhaiya', '300 minute kitne ghante hue batao bhaiya', '63 din kitne hafte hue batao bhaiya', '10 inch cm mein kitna hoga batao bhaiya', '2 ton kilo mein kitna hota hai bhaiya', '500 ml litre mein kitna hoga batao bhaiya', '9 km meter mein kitna hota hai bhaiya', '6 dozen kitne piece hote hain bhaiya', 'alarm lagao subah 6 baje uthna hai bhaiya', 'timer lagao 15 minute chai ke liye bhaiya', 'yaad dilao kal subah bank jana hai bhaiya', 'yaad dilao kal shaam match dekhna hai bhaiya', 'sikka uchhalo batao bhaiya', 'namaste kaise ho bhaiya', 'tumhara naam kya hai batao bhaiya', 'awaz kam karo jaldi bhaiya', 'mic band karo jaldi bhaiya', 'theme badlo dark karo jaldi bhaiya', 'theme badlo light karo jaldi bhaiya', 'bolna shuru karo jaldi bhaiya', 'chup ho jao jaldi bhaiya', 'ruk jao abhi bhaiya', 'shabd ulta karo sangam ka bhaiya', 'bada akshar mein likho india bhaiya', 'chhota akshar mein likho INDIA bhaiya']

BLOCKED = ['note wala note restore karo sangam', 'note wala note hide karo sangam', 'note wala note move karo sangam', 'note wala note sort karo sangam', 'note wala note upload karo sangam', 'note wala note import karo sangam', 'note wala note sync karo sangam', 'note wala note unpin karo sangam', 'note wala note unarchive karo sangam', 'note wala note kholo sangam', 'reminder wala reminder restore karo sangam', 'reminder wala reminder hide karo sangam', 'reminder wala reminder move karo sangam', 'reminder wala reminder sort karo sangam', 'reminder wala reminder upload karo sangam', 'reminder wala reminder sync karo sangam', 'aaj chaandi ka daam kitna hai sangam', 'kal aandhi aayegi kya sangam', 'bukhaar hai konsi dawa lu sangam', 'resume me kya likhu sangam', 'ek geet likho sangam', 'ek tokri aam kitne kilo hote hain', 'mere bag me kitne paise hain sangam', 'explain evaporation sangam']


def test_answered_twins():
    for text in ANSWERED:
        assert p(text) is not None, text


def test_blocked_create_nothing():
    for text in BLOCKED:
        assert p(text) is None, text


def test_root_fixes_and_controls():
    assert p("cricket academy 1200 mahina 6 mahine kul kitna bhaiya") == {
        "command": "calculate", "expression": "(1200)*(6)"}
    assert p("loan 200000 byaaj 10 percent saal byaaj kitna bhaiya") == {
        "command": "calculate", "expression": "(200000)*(10/100)"}
    # Mixed filler tails answer in any order.
    assert p("spoken english 2500 mahina 3 mahine kul kitna please bhaiya")
    assert p("typing course 800 mahina 4 mahine kul kitna bhaiya please")
    # Vocative tail is filler, not title/text content.
    assert p("yaad dilao kal subah bank jana hai bhaiya")["title"] == \
        "bank jana hai"
    assert p("bada akshar mein likho india bhaiya")["text"] == "india"
    # ...but bhaiya named as the word to write is content.
    assert p("bada akshar mein likho bhaiya please")["text"] == "bhaiya"
    # Real creates still work (controls), incl. restore/
    # kholo as ordinary note text and bhaiya as a person.
    assert p("note karo restore karna hai")["command"] == "note"
    assert p("note karo bhaiya ko phone karna hai")["command"] == "note"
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
    cases = ANSWERED + ["explain evaporation sangam"]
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
