"""P51B114-B: fresh chat/voice sweep twins + hijacks.

Probe (150 phrases, Hinglish + English, bhai/yaar
vocative tails and new everyday nouns) found 17
answered, 12 hijacks (note/reminder sudharo/archive/
pin/share/bhejo/dikhao/khatam/complete/rename/print
saved as creates; root guards extended), bhai/yaar
kept in reminder/alarm/case titles, and every
bhai/yaar-tail twin falling through (vocative is
filler like please; root strip in low + title strip).
Rest were fresh money-noun twins. After fix 129/150;
remaining 21 are blocked below.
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

ANSWERED = ['broadband 800 mahina 12 mahine kul kitna bhai', 'tuition fees 1500 mahina 10 mahine kul kitna bhai', 'dance class 1200 mahina 6 mahine kul kitna bhai', 'swimming fees 2000 mahina 3 mahine kul kitna bhai', 'cable tv 350 mahina 12 mahine kul kitna bhai', 'maid 6000 mahina 12 mahine kul kitna bhai', 'maali 4000 mahina 6 mahine kul kitna bhai', 'bai 5000 mahina 11 mahine kul kitna yaar', 'fruit wala 300 roz 20 din kul kitna bhai', 'chaat wala 150 roz 12 din kul kitna hua bhai', 'kulfi wala 60 roz 15 din kul kitna bhai', 'nai 100 roz 8 din kul kitna dena bhai', 'darzi 500 roz 4 din kul kitna dena bhai', 'plumber 600 ghanta 2 ghante kul kitna bhai', 'mistri 850 roz 7 din kul kitna dena bhai', 'samosa 15 ka 20 samosa kul kitna bhai', 'idli 40 ka 6 idli kul kitna bhai', 'dosa 120 ka 4 dosa kul kitna bhai', 'chhata 450 ka 2 chhata kul kitna bhai', 'bag 1100 ka 3 bag kul kitna bhai', 'bottle 250 ka 5 bottle kul kitna bhai', 'notebook 90 ka 8 notebook kul kitna bhai', 'diary 300 ka 2 diary kul kitna bhai', 'charger 700 ka 3 charger kul kitna bhai', 'earphone 1300 ka 2 earphone kul kitna bhai', 'kurta 900 ka 4 kurta kul kitna bhai', 'jeans 1600 ka 2 jeans kul kitna bhai', 'topi 200 ka 5 topi kul kitna bhai', 'moje 120 ka 6 moje kul kitna bhai', 'tauliya 350 ka 4 tauliya kul kitna bhai', 'kela 60 dozen 5 dozen kul kitna bhai', 'aam 250 kilo 3 kilo kul kitna hua bhai', 'amrood 100 kilo 2 kilo kul kitna bhai', 'papita 80 kilo 4 kilo kul kitna dena bhai', 'tarbooj 40 kilo 5 kilo kul kitna bhai', 'ghee 650 litre 2 litre kul kitna bhai', 'sarso tel 180 litre 5 litre kul kitna bhai', 'kurti 1400 discount 35 percent dena kitna bhai', 'ghadi 3000 par 20 percent chhoot ke baad kitna bhai', 'fridge 42000 12 mahine kist har mahina kitna bhai', 'scooter 85000 18 mahine emi mahina kitna padega bhai', 'karz 80000 byaaj 14 percent saal byaaj kitna bhai', 'rd 3000 mahina saal kul kitna bhai', 'bachat 7000 mahina saal kul kitna bhai', 'birthday kharcha 4500 9 dost barabar hissa kitna bhai', 'trip kharcha 12000 6 dost barabar hissa kitna bhai', 'rickshaw bhada 80 aana jaana kul kitna bhai', 'metro bhada 40 aana jaana kul kitna bhai', 'auto bhada 150 ek taraf dono taraf kul kitna yaar', 'scooter petrol 4 litre 180 km chali mileage kitna bhai', 'library fees 2400 saal mahina hisaab kitna bhai', '36 aur 48 ka mahattam samapvartak kitna hai bhai', '8 aur 14 ka laghuttam samapvartya kitna hai bhai', '41 abhajya sankhya hai kya batao bhai', 'marks 420 kul 600 percent kitna bana batao bhai', 'trikon ke kon 35 85 teesra kon kitna hoga bhai', '45 percent 800 ka kitna hoga batao bhai', '1 se 60 tak jod kitna hoga bhai', 'vritt paridhi trijya 21 kitni hogi batao bhai', 'vritt kshetraphal trijya 10 kitna hoga batao bhai', 'ghana aaytan bhuja 6 kitna hoga batao bhai', '9x barabar 72 x kitna hoga batao bhai', 'x jod 15 barabar 40 x kitna hoga batao bhai', 'bhinn 2/5 ko percent mein badlo batao bhai', '0.6 ko percent mein badlo batao bhai', 'xx ka matlab number kitna hai batao bhai', 'tan 45 degree value kitna hoga batao bhai', 'table sunao 13 ka batao bhai', '17 ka pahada sunao bhai', 'varg kshetraphal bhuja 15 kitna hoga bhai', 'ayat kshetraphal lambai 12 chaudai 7 kitna bhai', 'varg parimap bhuja 11 kitna hoga bhai', 'ayat parimap lambai 9 chaudai 4 kitna bhai', 'average nikalo 12 18 30 ka bhai', '90 ka 20 percent kitna hota hai bhai', '196 ka vargmool kitna hai batao bhai', '8 ka varg kitna hota hai batao bhai', '3 ka ghan kitna hota hai batao bhai', '3 ki ghaat 4 kitna hota hai batao bhai', 'kal date kya hogi bhai', 'aaj tarikh kya hai batao bhai', 'parso din kya hoga batao bhai', 'abhi samay kitna hai bhai', 'hafte me kitne ghante hote hain bhai', 'saal me kitne hafte hote hain bhai', 'february me kitne din hote hain bhai', 'janm saal 2012 umar kitni hogi abhi batao bhai', '2036 leap year hai kya batao bhai', '300 minute kitne ghante hue batao bhai', '42 din kitne hafte hue batao bhai', 'subah 4 se subah 7 tak kitne ghante hue bhai', 'raat 10 se subah 4 tak kitne ghante sone bhai', '15 inch cm mein kitna hoga batao bhai', '450 cm meter mein kitna hoga batao bhai', '8 meter feet mein kitna hoga batao bhai', '4 ton kilo mein kitna hota hai batao bhai', '900 ml litre mein kitna hoga batao bhai', '6 dozen kitne piece hote hain batao bhai', '9 km meter mein kitna hota hai batao bhai', '3500 meter km mein kitna hoga batao bhai', '7 feet inch mein kitne hote hain batao bhai', '60 inch feet mein kitna hoga batao bhai', '3 hectare square meter mein kitna batao bhai', '6 kilo gram mein kitna hota hai batao bhai', '4 litre ml mein kitna hoga batao bhai', '3 acre square feet mein kitna hota hai bhai', '600 gram kilo mein kitna hoga bhai', 'plot 25 feet 40 feet kshetraphal kitna hoga batao bhai', 'kamra lambai 14 feet chaudai 11 feet kshetraphal kitna bhai', 'speed 50 km ghanta 36 minute doori kitni bhai', 'doori 240 km speed 80 samay kitna lagega bhai', 'alarm lagao subah 6 baje uthna hai bhai', 'timer lagao 8 minute chai ke liye bhai', 'yaad dilao kal subah dawai leni hai bhai', 'yaad dilao kal shaam bazaar jana hai yaar', 'sikka uchhalo batao bhai', 'coin toss karo batao bhai', 'namaste kaise ho bhai', 'tumhara naam kya hai batao bhai', 'awaz kam karo jaldi bhai', 'mic band karo jaldi bhai', 'theme badlo dark karo jaldi bhai', 'theme badlo light karo jaldi bhai', 'bolna shuru karo jaldi bhai', 'chup ho jao jaldi bhai', 'ruk jao abhi bhai', 'shabd ulta karo kitab ka bhai', 'bada akshar mein likho kitab bhai', 'chhota akshar mein likho KITAB bhai']

BLOCKED = ['note wala note sudharo sangam', 'reminder wala reminder sudharo sangam', 'note wala note archive karo sangam', 'reminder wala reminder archive karo sangam', 'note wala note pin karo sangam', 'note wala note share karo sangam', 'note wala note bhejo sangam', 'note wala note dikhao sangam', 'reminder wala reminder khatam karo sangam', 'reminder wala reminder complete karo sangam', 'note wala note rename karo sangam', 'note wala note print karo sangam', 'task wala task sudharo sangam', 'goal wala goal sudharo sangam', 'aaj sone ka daam kitna hai sangam', 'kal match kaun jeetega sangam', 'sar dard hai konsi goli lu sangam', 'ek balti paani kitne litre hota hai', 'teacher ko chhutti kaise maangu sangam', 'ek kahani sunao sangam', 'explain gravity sangam']


def test_answered_twins():
    for text in ANSWERED:
        assert p(text) is not None, text


def test_blocked_create_nothing():
    for text in BLOCKED:
        assert p(text) is None, text


def test_root_fixes_and_controls():
    assert p("broadband 800 mahina 12 mahine kul kitna bhai") == {
        "command": "calculate", "expression": "(800)*(12)"}
    assert p("karz 80000 byaaj 14 percent saal byaaj kitna bhai") == {
        "command": "calculate", "expression": "(80000)*(14/100)"}
    # Vocative tail is filler, not title/text content.
    assert p("yaad dilao kal subah dawai leni hai bhai")["title"] == \
        "dawai leni hai"
    assert p("yaad dilao kal shaam bazaar jana hai yaar")["title"] == \
        "bazaar jana hai"
    assert p("bada akshar mein likho kitab bhai")["text"] == "kitab"
    # Real creates still work (controls), incl. pin/share
    # as ordinary note text and bhai as a person.
    assert p("note karo pin lena hai")["command"] == "note"
    assert p("note karo bhai ko phone karna hai")["command"] == "note"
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
    cases = ANSWERED + ["explain gravity sangam"]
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
