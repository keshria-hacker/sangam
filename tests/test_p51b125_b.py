"""P51B125-B: fresh chat/voice sweep twins + hijacks.

Probe (120 phrases, Hinglish + English, tau/tai
vocative and mixed please/dost/yaar+tau/tai
tails, new everyday nouns) found 3 of 96 intended
answered (all with tau/tai polluting
reminder/alarm/case titles), 16 hijacks (note/reminder
strikethrough/indent/outdent/spellcheck/paraphrase/
expand/shorten/justify/align/capitalize/ring/vibrate/
flash/popup/notify/trigger saved as
creates; root guards extended both grammars), and
every other tau/tai-tail twin falling through
(tau/tai is polite filler like chacha/chachi/mama/mami/
uncle/aunty/didi/bhaiya/dost/bhai/yaar/sir/madam; root tail
strip + title strip). Rest were fresh money-noun
twins. After fix 96/120; the remaining 24 are blocked
below. Phrases checked 0-duplicate against b108-b124
B test strings.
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

ANSWERED = ['astrology class 3000 mahina 4 mahine kul kitna tau', 'numerology class 2500 mahina 6 mahine kul kitna tai', 'vastu class 4000 mahina 3 mahine kul kitna please tau', 'knitting class 1500 mahina 8 mahine kul kitna tai please', 'weaving class 2000 mahina 5 mahine kul kitna tau', 'sculpture class 5500 mahina 4 mahine kul kitna tai', 'theatre class 3500 mahina 6 mahine kul kitna dost tau', 'kathak class 2800 mahina 7 mahine kul kitna yaar tai', 'tehri wala 450 roz 13 din kul kitna tau', 'pulao wala 600 roz 9 din kul kitna hua tai', 'khaman wala 350 roz 16 din kul kitna tau', 'fafda wala 300 roz 18 din kul kitna dena tai', 'thepla wala 380 roz 14 din kul kitna tau', 'handvo wala 420 roz 11 din kul kitna tai', 'appam wala 500 roz 10 din kul kitna dena please tau', 'blacksmith 800 ghanta 6 ghante kul kitna tau', 'goldsmith 1200 ghanta 5 ghante kul kitna tai', 'cobbler 400 ghanta 7 ghante kul kitna tau', 'barber 500 ghanta 8 ghante kul kitna tai', 'needle 15 ka 20 needle kul kitna tau', 'thread 60 ka 5 thread kul kitna tai', 'zipper 45 ka 12 zipper kul kitna tau', 'ribbon 30 ka 18 ribbon kul kitna tai', 'elastic 25 ka 16 elastic kul kitna please tau', 'velcro 70 ka 6 velcro kul kitna tai', 'buckle 35 ka 14 buckle kul kitna tau', 'hairpin 20 ka 25 hairpin kul kitna tai', 'cheeku 180 dozen 4 dozen kul kitna tau', 'kharbuja 240 dozen 3 dozen kul kitna tai', 'singhada 160 dozen 5 dozen kul kitna tau', 'suran 65 kilo 4 kilo kul kitna hua tai', 'cholai 45 kilo 6 kilo kul kitna tau', 'kankoda 90 kilo 3 kilo kul kitna dena tau', 'gilki 55 kilo 5 kilo kul kitna tai', 'bhatua 35 kilo 8 kilo kul kitna tau', 'kulfa 40 kilo 7 kilo kul kitna tai', 'mausambi ras 150 litre 3 litre kul kitna tau', 'tarbuj ras 120 litre 4 litre kul kitna tai', 'ganna ras 80 litre 5 litre kul kitna tau', 'bel ras 140 litre 2 litre kul kitna tai', 'vidhwa bhatta 1800 mahina saal kul kitna tau', 'divyang bhatta 2200 mahina saal kul kitna tai', 'tonga bhada 350 aana jaana kul kitna tau', 'steamer bhada 900 aana jaana kul kitna tai', 'cycle rickshaw bhada 200 aana jaana kul kitna please tau', 'janamdin kharcha 15000 12 dost barabar hissa kitna tai', 'grihapravesh kharcha 24000 16 dost barabar hissa kitna tau', 'vidaai kharcha 18000 15 dost barabar hissa kitna tai', 'achkan 8500 discount 25 percent dena kitna tau', 'bandhgala 7500 discount 20 percent dena kitna tai', 'pathani 3200 discount 30 percent dena kitna tau', 'dastane 500 par 20 percent chhoot ke baad kitna tai', 'rumal 200 par 25 percent chhoot ke baad kitna tau', 'waterpurifier 18000 6 mahine kist har mahina kitna tai', 'airpurifier 24000 8 mahine kist har mahina kitna tau', 'vacuumcleaner 15000 5 mahine kist har mahina kitna tai', 'almirah 28000 10 mahine emi mahina kitna padega tai', 'shoerack 9000 6 mahine emi mahina kitna padega tau', 'minibus petrol 60 litre 480 km chali mileage kitna tai', 'pickup petrol 45 litre 540 km chali mileage kitna tau', 'development fees 18000 saal mahina hisaab kitna tai', 'computer fees 24000 saal mahina hisaab kitna tau', '84 aur 56 ka mahattam samapvartak kitna hai tai', '24 aur 36 ka laghuttam samapvartya kitna hai tau', '97 abhajya sankhya hai kya batao tai', 'marks 720 kul 960 percent kitna bana batao tau', 'trikon ke kon 45 75 teesra kon kitna hoga tai', '35 percent 1200 ka kitna hoga batao tau', '1 se 50 tak jod kitna hoga tai', 'vritt paridhi trijya 28 kitni hogi batao tau', 'average nikalo 25 35 45 ka tai', '2025 ka vargmool kitna hai batao tau', '31 ka varg kitna hota hai batao tai', '11 ka ghan kitna hota hai batao tau', 'kal date kya hogi tai', 'kal din kya hoga tau', 'abhi samay kitna hai tai', 'saal me kitne din hote hain tau', '720 minute kitne ghante hue batao tai', '84 din kitne hafte hue batao tau', '24 inch cm mein kitna hoga batao tai', '3 ton kilo mein kitna hota hai tau', '1250 ml litre mein kitna hoga batao tai', '7 dozen kitne piece hote hain tau', 'alarm lagao subah 6 baje yoga karna hai tai', 'timer lagao 40 minute dhyaan ke liye tau', 'yaad dilao kal subah report bhejni hai tai', 'sikka uchhalo batao tau', 'namaste kaise ho tau', 'tumhara naam kya hai batao tai', 'awaz kam karo jaldi tau', 'mic band karo jaldi tai', 'theme badlo dark karo jaldi tau', 'bolna shuru karo jaldi tai', 'shabd ulta karo india ka tai', 'bada akshar mein likho delhi tau']

BLOCKED = ['note wala note strikethrough karo sangam', 'note wala note indent karo sangam', 'note wala note outdent karo sangam', 'note wala note spellcheck karo sangam', 'note wala note paraphrase karo sangam', 'note wala note expand karo sangam', 'note wala note shorten karo sangam', 'note wala note justify karo sangam', 'note wala note align karo sangam', 'note wala note capitalize karo sangam', 'reminder wala reminder ring karo sangam', 'reminder wala reminder vibrate karo sangam', 'reminder wala reminder flash karo sangam', 'reminder wala reminder popup karo sangam', 'reminder wala reminder notify karo sangam', 'reminder wala reminder trigger karo sangam', 'aaj chandi ka daam kitna hai sangam', 'kal baarish hogi kya sangam', 'sir dard hai konsi dawai lu sangam', 'anchoring me pehle kya bolu sangam', 'ek kahani likho sangam', 'ek ghada paani kitne litre hota hai', 'mere bag me kitne paise hain sangam', 'explain photosynthesis sangam']


def test_answered_twins():
    for text in ANSWERED:
        assert p(text) is not None, text


def test_blocked_create_nothing():
    for text in BLOCKED:
        assert p(text) is None, text


def test_root_fixes_and_controls():
    assert p("astrology class 3000 mahina 4 mahine kul kitna tau") == {
        "command": "calculate", "expression": "(3000)*(4)"}
    assert p("janamdin kharcha 15000 12 dost barabar hissa kitna tai") == {
        "command": "divided_among", "amount": 15000.0, "people": 12}
    # Mixed filler tails answer in any order.
    assert p("vastu class 4000 mahina 3 mahine kul kitna please tau")
    assert p("knitting class 1500 mahina 8 mahine kul kitna tai please")
    # Vocative tail is filler, not title/text content.
    assert p("yaad dilao kal subah report bhejni hai tai")["title"] == \
        "report bhejni hai"
    assert p("alarm lagao subah 6 baje yoga karna hai tai")["title"] == \
        "yoga karna"
    assert p("bada akshar mein likho delhi tau")["text"] == "delhi"
    # ...but tau/tai named as the word to write is content.
    assert p("bada akshar mein likho tau please")["text"] == "tau"
    assert p("bada akshar mein likho tai please")["text"] == "tai"
    # Date/voice jaldi/batao twins.
    assert p("kal din kya hoga tau") == {"command": "date", "offset_days": 1}
    assert p("bolna shuru karo jaldi tai") == {
        "command": "spoken_replies", "value": True}
    # Real creates still work (controls), incl. expand
    # as ordinary note text and tau/tai as people.
    assert p("note karo expand karna hai")["command"] == "note"
    assert p("note karo tau ko phone karna hai")["command"] == "note"
    assert p("note karo tai ko file bhejna hai")["command"] == "note"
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
