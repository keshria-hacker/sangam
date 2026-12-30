"""P51B112-B: fresh chat/voice sweep twins + hijacks.

Probe (127 phrases, Hinglish + English) found 21
answered, 4 hijacks (note saaf/pura, reminder
aage-badhao/rok saved as creates; root guards
extended), "yaad dilao kal subah dawai leni hai
sangam" keeping "sangam" in the title (root strip),
and "ayat kshetraphal lambai 10 chaudai 5 kitna
sangam" answering geometry with a missing side
(b=None; root refuse in both branches). Rest were
fresh twins (new money nouns, batao/jaldi/sangam
tails, alarm/timer lagao, bare voice orders).
After fix 110/127; remaining 17 are blocked below.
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

ANSWERED = ['alarm set karo raat 10 baje sona hai sangam', 'alarm lagao subah 6 baje uthna hai sangam', 'timer lagao 10 minute chai ke liye sangam', 'yaad dilao kal subah dawai leni hai sangam', 'internet bill 700 mahina 12 mahine kul kitna', 'mobile recharge 300 mahina saal kul kitna', 'dhoodh wala 50 roz 30 din kul kitna dena', 'akhbaar 10 roz 30 din kul kitna hua', 'parking 50 roz 20 din kul kitna', 'gym fees 1000 mahina 6 mahine kul kitna', 'carpenter 900 roz 4 din kul kitna dena', 'electrician 500 ghanta 2 ghante kul kitna', 'ola 30 km 10 km kul bhada kitna', 'tempo 20 km 15 km kul kitna hua', 'parcel 120 packet 3 packet kul kitna', 'atta 40 kilo 10 kilo kul kitna hua', 'chawal 70 kg 5 kg kul kitna dena', 'sabun 35 ka 6 sabun kul kitna', 'seb 180 kilo 2 kilo kul kitna hua', 'anda 90 dozen 3 dozen kul kitna dena', 'tel 150 litre 3 litre kul kitna hua', 'petrol 105 litre 4 litre kul kitna dena', 'dinner kharcha 2400 6 dost barabar hissa kitna', 'room kiraya 12000 3 dost barabar hissa kitna', 'saree 2000 discount 30 percent dena kitna', 'jacket 2500 par 20 percent chhoot ke baad kitna', 'washing machine 30000 10 mahine kist har mahina kitna', 'laptop 60000 12 mahine emi mahina kitna padega', 'udhaar 20000 byaaj 10 percent saal byaaj kitna', 'bank jama 100000 byaaj 6 percent 3 saal kul byaaj kitna', 'college fees 60000 saal mahina hisaab kitna', 'car petrol 10 litre 150 km chali mileage kitna', 'train bhada 500 aana jaana kul kitna', 'cab bhada 400 ek taraf dono taraf kul kitna', 'bijli bill 900 mahina 6 mahine kul kitna sangam', 'kiraya 8000 mahina 11 mahine kul kitna batao', 'salary 50000 mahina saal kul kitna batao', 'chai 20 roz 30 din kul kitna sangam', '24 aur 36 ka mahattam samapvartak kitna hai', '6 aur 8 ka laghuttam samapvartya kitna hai', '29 abhajya sankhya hai kya batao', 'marks 450 kul 500 percent kitna bana batao', 'trikon ke kon 50 60 teesra kon kitna hoga', '20 percent 500 ka kitna hoga batao', '1 se 100 tak jod kitna hoga', 'vritt paridhi trijya 7 kitni hogi batao', 'vritt kshetraphal trijya 7 kitna hoga batao', 'ghana aaytan bhuja 4 kitna hoga batao', '5x barabar 40 x kitna hoga batao', 'x jod 9 barabar 20 x kitna hoga batao', 'bhinn 3/4 ko percent mein badlo batao', '0.75 ko percent mein badlo batao', 'xiv ka matlab number kitna hai batao', 'sin 30 degree value kitna hoga batao', 'table sunao 9 ka batao', '12 ka pahada batao jaldi', 'varg kshetraphal bhuja 9 kitna hoga sangam', 'ayat kshetraphal lambai 10 chaudai 5 kitna sangam', 'varg parimap bhuja 9 kitna hoga sangam', 'ayat parimap lambai 10 chaudai 5 kitna sangam', 'average nikalo 10 20 30 ka sangam', '60 ka 25 percent kitna hota hai sangam', 'kal date kya hogi sangam', 'aaj tarikh kya hai sangam batao', 'parso din kya hoga batao sangam', 'abhi samay kitna hai sangam', 'hafte me kitne ghante hote hain sangam', 'saal me kitne hafte hote hain sangam', 'february me kitne din hote hain sangam', 'janm saal 2005 umar kitni hogi abhi batao', '2028 leap year hai kya batao', '180 minute kitne ghante hue batao', '28 din kitne hafte hue batao', '90 second kitne minute hue batao sangam', '48 ghante kitne din hue batao sangam', 'subah 6 se subah 9 tak kitne ghante hue sangam', 'raat 10 se subah 6 tak kitne ghante sone sangam', '10 inch cm mein kitna hoga batao', '200 cm meter mein kitna hoga batao', '5 meter feet mein kitna hoga batao', '2 ton kilo mein kitna hota hai batao', '500 ml litre mein kitna hoga batao', '4 dozen kitne piece hote hain batao', '3 km meter mein kitna hota hai batao', '1500 meter km mein kitna hoga batao', '6 feet inch mein kitne hote hain batao', '36 inch feet mein kitna hoga batao', '1 hectare square meter mein kitna batao', '3 kilo gram mein kitna hota hai batao', '2 litre ml mein kitna hoga batao', '1 acre square feet mein kitna hota hai sangam', 'plot 30 feet 40 feet kshetraphal kitna hoga batao', 'kamra lambai 12 feet chaudai 10 feet kshetraphal kitna sangam', 'speed 60 km ghanta 30 minute doori kitni sangam', 'doori 120 km speed 60 samay kitna lagega sangam', '100 gram kilo mein kitna hoga sangam', '250 ml litre mein kitna hoga sangam', 'sikka uchhalo batao sangam', 'coin toss karo batao', 'namaste sangam kaise ho tum', 'tumhara naam kya hai sangam batao', 'awaz kam karo sangam jaldi', 'mic band karo sangam jaldi', 'theme badlo sangam dark karo jaldi', 'bolna shuru karo sangam jaldi', 'chup ho jao sangam jaldi', 'ruk jao sangam abhi', 'shabd ulta karo sangam ka', 'bada akshar mein likho sangam', 'chhota akshar mein likho SANGAM']

BLOCKED = ['note wala note saaf karo sangam', 'reminder wala reminder aage badhao sangam', 'note wala note pura karo sangam', 'reminder wala reminder rok do sangam', 'task wala task pura mark karo sangam', 'goal wala goal band karo sangam', 'mahine me kitne din hote hain sangam', 'aaj petrol ka daam kitna hai sangam', 'kal baarish hogi kya sangam', 'meri shaadi kab hogi sangam', 'sar dard hai konsi dawai lu sangam', 'ek glass doodh kitne ml hota hai', 'interview me kya bolu sangam', 'ek kahani sunao sangam', 'explain gravity sangam', 'note wala note hatao sangam', 'reminder wala reminder delete karo sangam']


def test_answered_twins():
    for text in ANSWERED:
        assert p(text) is not None, text


def test_blocked_create_nothing():
    for text in BLOCKED:
        assert p(text) is None, text


def test_root_fixes_and_controls():
    assert p("internet bill 700 mahina 12 mahine kul kitna") == {
        "command": "calculate", "expression": "(700)*(12)"}
    assert p("ayat kshetraphal lambai 10 chaudai 5 kitna sangam") == {
        "command": "geometry", "kind": "area_rectangle",
        "a": 10.0, "b": 5.0}
    alarm = p("alarm lagao subah 6 baje uthna hai sangam")
    assert alarm["title"] == "uthna"
    assert alarm["due"] == {"kind": "next_at", "hour": 6, "minute": 0}
    timer = p("timer lagao 10 minute chai ke liye sangam")
    assert timer["title"] == "chai" and timer["timer_seconds"] == 600
    yaad = p("yaad dilao kal subah dawai leni hai sangam")
    assert "sangam" not in yaad["title"]
    # Real creates still work (controls).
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
