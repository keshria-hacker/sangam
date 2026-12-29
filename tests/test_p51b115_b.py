"""P51B115-B: fresh chat/voice sweep twins + hijacks.

Probe (136 phrases, Hinglish + English, dost vocative
and mixed please/bhai/yaar+dost tails, new everyday
nouns) found 21 answered, 16 hijacks (note/reminder
lock/unlock/duplicate/export/download/tag/star/
favourite/merge/backup saved as creates; root guards
extended), dost kept in reminder/alarm/case titles,
and every dost-tail twin falling through (dost is
filler like bhai/yaar; mixed tails also fell through
under the old per-filler strip order; root is one
repeated tail strip + title strip). Rest were fresh
money-noun twins. After fix 112/136; remaining 24
are blocked below.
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

ANSWERED = ['yoga class 1000 mahina 6 mahine kul kitna dost', 'karate class 800 mahina 9 mahine kul kitna dost', 'music class 1500 mahina 8 mahine kul kitna please dost', 'drawing class 700 mahina 10 mahine kul kitna dost please', 'hostel fees 9000 mahina 5 mahine kul kitna dost', 'society maintenance 2500 mahina 12 mahine kul kitna dost', 'parking 1200 mahina 12 mahine kul kitna bhai dost', 'akhbaar wala 250 mahina 12 mahine kul kitna dost', 'doodh wala 1800 mahina 6 mahine kul kitna yaar dost', 'computer course 3000 mahina 4 mahine kul kitna dost', 'phool wala 200 roz 15 din kul kitna dost', 'juice wala 120 roz 10 din kul kitna hua dost', 'momos wala 180 roz 9 din kul kitna dost', 'golgappa wala 90 roz 14 din kul kitna dena dost', 'badhai 900 roz 6 din kul kitna dena dost', 'bijli wala 700 roz 3 din kul kitna dost', 'mechanic 800 roz 5 din kul kitna dena please dost', 'halwai 1100 roz 4 din kul kitna dost', 'tutor 500 ghanta 3 ghante kul kitna dost', 'coach 1000 ghanta 2 ghante kul kitna dost', 'photographer 2000 ghanta 4 ghante kul kitna dost', 'pencil 10 ka 30 pencil kul kitna dost', 'eraser 5 ka 20 eraser kul kitna dost', 'scale 30 ka 4 scale kul kitna dost', 'geometry box 250 ka 2 geometry box kul kitna dost', 'tiffin box 400 ka 3 tiffin box kul kitna dost', 'mug 150 ka 6 mug kul kitna dost', 'plate 200 ka 8 plate kul kitna dost', 'kambal 1200 ka 2 kambal kul kitna dost', 'takiya 500 ka 4 takiya kul kitna dost', 'chadar 800 ka 3 chadar kul kitna please dost', 'parda 1500 ka 2 parda kul kitna dost', 'pankha 2800 ka 2 pankha kul kitna dost', 'bulb 120 ka 10 bulb kul kitna dost', 'tubelight 350 ka 4 tubelight kul kitna dost', 'anda 90 dozen 4 dozen kul kitna dost', 'nimbu 60 dozen 3 dozen kul kitna dost', 'seb 200 kilo 2 kilo kul kitna hua dost', 'nashpati 160 kilo 3 kilo kul kitna dost', 'kheera 60 kilo 4 kilo kul kitna dost', 'tamatar 50 kilo 5 kilo kul kitna dena dost', 'pyaaz 40 kilo 10 kilo kul kitna dost', 'aalu 35 kilo 8 kilo kul kitna dost', 'lehsun 300 kilo 2 kilo kul kitna dost', 'doodh 66 litre 15 litre kul kitna dost', 'petrol 105 litre 20 litre kul kitna dost', 'diesel 92 litre 30 litre kul kitna dost', 'nariyal tel 320 litre 2 litre kul kitna dost', 'refined tel 160 litre 5 litre kul kitna dost', 'saree 2500 discount 40 percent dena kitna dost', 'jacket 3200 par 25 percent chhoot ke baad kitna dost', 'sweater 1800 discount 30 percent dena kitna dost', 'washing machine 36000 12 mahine kist har mahina kitna dost', 'tv 54000 18 mahine emi mahina kitna padega dost', 'laptop 66000 12 mahine kist har mahina kitna dost', 'ac 48000 24 mahine emi mahina kitna padega dost', 'udhaar 50000 byaaj 12 percent saal byaaj kitna dost', 'pocket money 2000 mahina saal kul kitna dost', 'gullak 4500 mahina saal kul kitna dost', 'party kharcha 8000 10 dost barabar hissa kitna dost', 'dinner kharcha 3600 6 dost barabar hissa kitna dost', 'lunch kharcha 2100 7 dost barabar hissa kitna dost', 'cab bhada 350 aana jaana kul kitna dost', 'train bhada 450 aana jaana kul kitna dost', 'tempo bhada 600 aana jaana kul kitna please dost', 'bike petrol 3 litre 165 km chali mileage kitna dost', 'car petrol 10 litre 140 km chali mileage kitna dost', 'school fees 36000 saal mahina hisaab kitna dost', 'insurance 24000 saal mahina hisaab kitna dost', '52 aur 65 ka mahattam samapvartak kitna hai dost', '12 aur 18 ka laghuttam samapvartya kitna hai dost', '53 abhajya sankhya hai kya batao dost', 'marks 510 kul 600 percent kitna bana batao dost', 'trikon ke kon 50 60 teesra kon kitna hoga dost', '35 percent 900 ka kitna hoga batao dost', '1 se 80 tak jod kitna hoga dost', 'vritt paridhi trijya 14 kitni hogi batao dost', 'varg kshetraphal bhuja 18 kitna hoga dost', 'ayat kshetraphal lambai 15 chaudai 6 kitna dost', 'average nikalo 20 30 40 ka dost', '250 ka vargmool kitna hai batao dost', '12 ka varg kitna hota hai batao dost', '5 ka ghan kitna hota hai batao dost', '2 ki ghaat 6 kitna hota hai batao dost', 'kal date kya hogi dost', 'aaj tarikh kya hai batao dost', 'abhi samay kitna hai dost', 'saal me kitne mahine hote hain dost', '240 minute kitne ghante hue batao dost', '56 din kitne hafte hue batao dost', '20 inch cm mein kitna hoga batao dost', '5 ton kilo mein kitna hota hai batao dost', '750 ml litre mein kitna hoga batao dost', '12 km meter mein kitna hota hai dost', '8 dozen kitne piece hote hain dost', 'alarm lagao subah 5 baje uthna hai dost', 'timer lagao 12 minute chai ke liye dost', 'yaad dilao kal subah report bhejni hai dost', 'yaad dilao kal shaam class jana hai dost', 'sikka uchhalo batao dost', 'namaste kaise ho dost', 'tumhara naam kya hai batao dost', 'awaz kam karo jaldi dost', 'mic band karo jaldi dost', 'theme badlo dark karo jaldi dost', 'theme badlo light karo jaldi dost', 'bolna shuru karo jaldi dost', 'chup ho jao jaldi dost', 'ruk jao abhi dost', 'shabd ulta karo dost ka dost', 'bada akshar mein likho sangam dost', 'chhota akshar mein likho SANGAM dost']

BLOCKED = ['note wala note lock karo sangam', 'note wala note unlock karo sangam', 'note wala note duplicate karo sangam', 'note wala note export karo sangam', 'note wala note download karo sangam', 'note wala note tag karo sangam', 'note wala note star karo sangam', 'note wala note favourite karo sangam', 'note wala note merge karo sangam', 'note wala note backup karo sangam', 'reminder wala reminder lock karo sangam', 'reminder wala reminder duplicate karo sangam', 'reminder wala reminder export karo sangam', 'reminder wala reminder download karo sangam', 'reminder wala reminder tag karo sangam', 'reminder wala reminder star karo sangam', 'aaj taambe ka daam kitna hai sangam', 'kal dhoop niklegi kya sangam', 'pet dard hai konsi dawa lu sangam', 'boss se chhutti kaise maangu sangam', 'ek kavita likho sangam', 'ek ghada paani kitne litre hota hai', 'meri jeb me kitne paise hain sangam', 'explain photosynthesis sangam']


def test_answered_twins():
    for text in ANSWERED:
        assert p(text) is not None, text


def test_blocked_create_nothing():
    for text in BLOCKED:
        assert p(text) is None, text


def test_root_fixes_and_controls():
    assert p("yoga class 1000 mahina 6 mahine kul kitna dost") == {
        "command": "calculate", "expression": "(1000)*(6)"}
    assert p("udhaar 50000 byaaj 12 percent saal byaaj kitna dost") == {
        "command": "calculate", "expression": "(50000)*(12/100)"}
    # Mixed filler tails answer in any order.
    assert p("music class 1500 mahina 8 mahine kul kitna please dost")
    assert p("drawing class 700 mahina 10 mahine kul kitna dost please")
    # Vocative tail is filler, not title/text content.
    assert p("yaad dilao kal subah report bhejni hai dost")["title"] == \
        "report bhejni hai"
    assert p("bada akshar mein likho sangam dost")["text"] == "sangam"
    # ...but dost named as the word to write is content.
    assert p("bada akshar mein likho dost please")["text"] == "dost"
    # Real creates still work (controls), incl. lock/tag
    # as ordinary note text and dost as a person.
    assert p("note karo lock lena hai")["command"] == "note"
    assert p("note karo dost ko phone karna hai")["command"] == "note"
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
    cases = ANSWERED + ["explain photosynthesis sangam"]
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
