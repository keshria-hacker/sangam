"""P51B113-B: fresh chat/voice sweep twins + hijacks.

Probe (131 phrases, Hinglish + English, please/zara
tails and new everyday nouns) found 71 answered, 4
hijacks (note/reminder theek/copy saved as creates;
root guards extended), and "yaad dilao kal subah
dawai leni hai please" keeping "please" in the title
(root strip, same place as the b112 sangam strip).
Rest were fresh twins (new money nouns, ghaat,
sangam-less date/voice orders). After fix 116/131;
remaining 15 are blocked below.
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

ANSWERED = ['wifi bill 600 mahina 12 mahine kul kitna please', 'coaching fees 2000 mahina 8 mahine kul kitna please', 'dhobi 30 roz 25 din kul kitna please', 'press wala 20 roz 20 din kul kitna dena please', 'sabzi wala 200 roz 15 din kul kitna hua please', 'painter 800 roz 5 din kul kitna dena please', 'driver 15000 mahina 12 mahine kul kitna please', 'watchman 12000 mahina 6 mahine kul kitna zara', 'delivery 40 packet 50 packet kul kitna please', 'porter 300 ghanta 3 ghante kul kitna please', 'mason 700 roz 6 din kul kitna dena please', 'haircut 200 ka 4 haircut kul kitna please', 'movie ticket 250 ka 5 ticket kul kitna please', 'book 499 ka 3 book kul kitna please', 'pen 20 ka 12 pen kul kitna please', 'copy 60 ka 10 copy kul kitna please', 'angoor 120 kilo 2 kilo kul kitna hua please', 'santra 80 dozen 4 dozen kul kitna dena please', 'paneer 400 kilo 2 kilo kul kitna hua please', 'shahad 600 litre 2 litre kul kitna dena please', 'bus pass 800 mahina 12 mahine kul kitna please', 'metro card 1500 mahina 6 mahine kul kitna please', 'hostel fees 5000 mahina 10 mahine kul kitna please', 'tiffin 3000 mahina 12 mahine kul kitna please', 'mess 2500 mahina 10 mahine kul kitna please', 'rent 9000 mahina 11 mahine kul kitna please', 'gas cylinder 900 ka 6 cylinder kul kitna please', 'shampoo 180 ka 3 shampoo kul kitna please', 'toothpaste 95 ka 4 toothpaste kul kitna please', 'joota 1500 discount 40 percent dena kitna please', 'shirt 1200 par 25 percent chhoot ke baad kitna please', 'mobile 18000 9 mahine kist har mahina kitna please', 'bike 90000 24 mahine emi mahina kitna padega please', 'loan 50000 byaaj 12 percent saal byaaj kitna please', 'sip 5000 mahina saal kul kitna please', 'savings 10000 mahina saal kul kitna please', 'picnic kharcha 3600 9 dost barabar hissa kitna please', 'hotel kharcha 8000 4 dost barabar hissa kitna please', 'taxi bhada 350 aana jaana kul kitna please', 'bus bhada 60 aana jaana kul kitna please', 'auto bhada 120 ek taraf dono taraf kul kitna please', 'bike petrol 5 litre 250 km chali mileage kitna please', 'school fees 36000 saal mahina hisaab kitna please', '18 aur 24 ka mahattam samapvartak kitna hai please', '9 aur 12 ka laghuttam samapvartya kitna hai please', '31 abhajya sankhya hai kya batao please', 'marks 380 kul 500 percent kitna bana batao please', 'trikon ke kon 40 70 teesra kon kitna hoga please', '30 percent 400 ka kitna hoga batao please', '1 se 50 tak jod kitna hoga please', 'vritt paridhi trijya 14 kitni hogi batao please', 'ghana aaytan bhuja 5 kitna hoga batao please', '7x barabar 56 x kitna hoga batao please', 'x jod 12 barabar 30 x kitna hoga batao please', 'bhinn 1/2 ko percent mein badlo batao please', '0.25 ko percent mein badlo batao please', 'xv ka matlab number kitna hai batao please', 'cos 60 degree value kitna hoga batao please', 'table sunao 7 ka batao please', '15 ka pahada sunao please', 'varg kshetraphal bhuja 12 kitna hoga please', 'ayat kshetraphal lambai 8 chaudai 6 kitna please', 'average nikalo 5 15 25 ka please', '80 ka 10 percent kitna hota hai please', '144 ka vargmool kitna hai batao please', '5 ka varg kitna hota hai batao please', '4 ka ghan kitna hota hai batao please', '2 ki ghaat 10 kitna hota hai batao please', 'kal date kya hogi please', 'aaj tarikh kya hai batao please', 'parso din kya hoga batao please', 'abhi samay kitna hai please', 'hafte me kitne ghante hote hain please', 'saal me kitne hafte hote hain please', 'february me kitne din hote hain please', 'janm saal 2010 umar kitni hogi abhi batao please', '2032 leap year hai kya batao please', '240 minute kitne ghante hue batao please', '35 din kitne hafte hue batao please', 'subah 5 se subah 8 tak kitne ghante hue please', 'raat 11 se subah 5 tak kitne ghante sone please', '12 inch cm mein kitna hoga batao please', '300 cm meter mein kitna hoga batao please', '10 meter feet mein kitna hoga batao please', '3 ton kilo mein kitna hota hai batao please', '750 ml litre mein kitna hoga batao please', '5 dozen kitne piece hote hain batao please', '7 km meter mein kitna hota hai batao please', '2500 meter km mein kitna hoga batao please', '5 feet inch mein kitne hote hain batao please', '48 inch feet mein kitna hoga batao please', '2 hectare square meter mein kitna batao please', '4 kilo gram mein kitna hota hai batao please', '3 litre ml mein kitna hoga batao please', '2 acre square feet mein kitna hota hai please', '500 gram kilo mein kitna hoga please', 'plot 20 feet 30 feet kshetraphal kitna hoga batao please', 'kamra lambai 10 feet chaudai 8 feet kshetraphal kitna please', 'speed 40 km ghanta 45 minute doori kitni please', 'doori 180 km speed 60 samay kitna lagega please', 'alarm lagao subah 5 baje uthna hai please', 'timer lagao 5 minute chai ke liye please', 'yaad dilao kal subah dawai leni hai please', 'sikka uchhalo batao please', 'coin toss karo batao please', 'namaste kaise ho please', 'tumhara naam kya hai batao please', 'awaz kam karo jaldi please', 'mic band karo jaldi please', 'theme badlo dark karo jaldi please', 'bolna shuru karo jaldi please', 'chup ho jao jaldi please', 'ruk jao abhi please', 'shabd ulta karo dost ka please', 'bada akshar mein likho dost please', 'chhota akshar mein likho DOST please']

BLOCKED = ['note wala note badlo sangam', 'note wala note theek karo sangam', 'reminder wala reminder badlo sangam', 'reminder wala reminder theek karo sangam', 'task wala task badlo sangam', 'goal wala goal badlo sangam', 'note wala note copy karo sangam', 'reminder wala reminder copy karo sangam', 'aaj chandi ka daam kitna hai sangam', 'kal cricket kaun jeetega sangam', 'pet dard hai konsi dawai lu sangam', 'ek bartan paani kitne litre hota hai', 'boss ko chhutti kaise maangu sangam', 'ek geet sunao sangam', 'explain black hole sangam']


def test_answered_twins():
    for text in ANSWERED:
        assert p(text) is not None, text


def test_blocked_create_nothing():
    for text in BLOCKED:
        assert p(text) is None, text


def test_root_fixes_and_controls():
    assert p("wifi bill 600 mahina 12 mahine kul kitna please") == {
        "command": "calculate", "expression": "(600)*(12)"}
    assert p("2 ki ghaat 10 kitna hota hai batao please") == {
        "command": "calculate", "expression": "(2)**(10)"}
    yaad = p("yaad dilao kal subah dawai leni hai please")
    assert yaad["title"] == "dawai leni hai"
    # Real creates still work (controls), incl. copy as
    # ordinary note text.
    assert p("note karo copy lena hai")["command"] == "note"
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
    cases = ANSWERED + ["explain black hole sangam"]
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
