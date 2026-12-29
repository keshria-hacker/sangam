"""P51B126-B: fresh chat/voice sweep twins + hijacks.

Probe (120 phrases, Hinglish + English, bua/phupha
vocative and mixed please/dost/yaar+bua/phupha
tails, new everyday nouns) found 3 of 96 intended
answered (all with bua/phupha polluting
reminder/alarm/case titles), 16 hijacks (note/reminder
superscript/subscript/footnote/header/footer/bullet/
numbering/spacing/margins/columns/chime/buzz/beep/
glow/wake/ping saved as
creates; root guards extended both grammars), and
every other bua/phupha-tail twin falling through
(bua/phupha is polite filler like tau/tai/chacha/chachi/
mama/mami/uncle/aunty/didi/bhaiya/dost/bhai/yaar/sir/madam;
root tail strip + title strip). Rest were fresh
money-noun twins. After fix 96/120; the remaining 24
are blocked below. Phrases checked 0-duplicate
against b108-b125 B test strings.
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

ANSWERED = ['macrame class 1800 mahina 6 mahine kul kitna bua', 'rangoli class 1200 mahina 5 mahine kul kitna phupha', 'ikebana class 3200 mahina 4 mahine kul kitna please bua', 'quilling class 1600 mahina 7 mahine kul kitna phupha please', 'decoupage class 2100 mahina 6 mahine kul kitna bua', 'resinart class 4500 mahina 3 mahine kul kitna phupha', 'candlemaking class 1900 mahina 8 mahine kul kitna dost bua', 'soapmaking class 1700 mahina 9 mahine kul kitna yaar phupha', 'chivda wala 320 roz 15 din kul kitna bua', 'khakhra wala 280 roz 12 din kul kitna hua phupha', 'farsan wala 410 roz 11 din kul kitna bua', 'sev wala 260 roz 17 din kul kitna dena phupha', 'bhujia wala 300 roz 14 din kul kitna bua', 'namkeen wala 370 roz 13 din kul kitna phupha', 'mathri wala 240 roz 19 din kul kitna dena please bua', 'machinist 900 ghanta 6 ghante kul kitna bua', 'glazier 650 ghanta 7 ghante kul kitna phupha', 'upholsterer 750 ghanta 5 ghante kul kitna bua', 'locksmith 550 ghanta 8 ghante kul kitna phupha', 'button 12 ka 30 button kul kitna bua', 'hook 18 ka 22 hook kul kitna phupha', 'lace 40 ka 9 lace kul kitna bua', 'fringe 55 ka 7 fringe kul kitna phupha', 'tassel 65 ka 8 tassel kul kitna please bua', 'sequin 22 ka 25 sequin kul kitna phupha', 'bead 14 ka 40 bead kul kitna bua', 'pompom 28 ka 16 pompom kul kitna phupha', 'karonda 140 dozen 5 dozen kul kitna bua', 'shahtoot 220 dozen 3 dozen kul kitna phupha', 'loquat 260 dozen 4 dozen kul kitna bua', 'ratalu 70 kilo 4 kilo kul kitna hua phupha', 'barbati 60 kilo 6 kilo kul kitna bua', 'semphali 50 kilo 7 kilo kul kitna dena bua', 'guarphali 80 kilo 3 kilo kul kitna phupha', 'drumstick 110 kilo 2 kilo kul kitna bua', 'kamalkakdi 130 kilo 3 kilo kul kitna phupha', 'kokam ras 160 litre 3 litre kul kitna bua', 'kairi ras 130 litre 4 litre kul kitna phupha', 'khas ras 110 litre 5 litre kul kitna bua', 'tulsi ras 180 litre 2 litre kul kitna phupha', 'berojgari bhatta 2500 mahina saal kul kitna bua', 'prasuti bhatta 6000 mahina saal kul kitna phupha', 'shikara bhada 800 aana jaana kul kitna bua', 'pony bhada 500 aana jaana kul kitna phupha', 'camel bhada 700 aana jaana kul kitna please bua', 'annaprashan kharcha 12000 10 dost barabar hissa kitna phupha', 'naamkaran kharcha 9000 12 dost barabar hissa kitna bua', 'upnayan kharcha 21000 14 dost barabar hissa kitna phupha', 'waistcoat 4500 discount 20 percent dena kitna bua', 'bundi 3800 discount 25 percent dena kitna phupha', 'mojari 1600 discount 30 percent dena kitna bua', 'jutti 900 par 20 percent chhoot ke baad kitna phupha', 'pagdi 700 par 10 percent chhoot ke baad kitna bua', 'aircooler 15000 5 mahine kist har mahina kitna phupha', 'roomheater 8000 4 mahine kist har mahina kitna bua', 'induction 6000 6 mahine kist har mahina kitna phupha', 'divan 24000 8 mahine emi mahina kitna padega phupha', 'bunkbed 32000 10 mahine emi mahina kitna padega bua', 'sedan petrol 40 litre 560 km chali mileage kitna phupha', 'coupe petrol 35 litre 420 km chali mileage kitna bua', 'examination fees 6000 saal mahina hisaab kitna phupha', 'annual fees 36000 saal mahina hisaab kitna bua', '96 aur 64 ka mahattam samapvartak kitna hai phupha', '18 aur 27 ka laghuttam samapvartya kitna hai bua', '89 abhajya sankhya hai kya batao phupha', 'marks 630 kul 900 percent kitna bana batao bua', 'trikon ke kon 55 65 teesra kon kitna hoga phupha', '45 percent 1600 ka kitna hoga batao bua', '1 se 40 tak jod kitna hoga phupha', 'vritt paridhi trijya 21 kitni hogi batao bua', 'average nikalo 30 40 50 ka phupha', '1024 ka vargmool kitna hai batao bua', '27 ka varg kitna hota hai batao phupha', '9 ka ghan kitna hota hai batao bua', 'kal date kya hogi phupha', 'kal din kya hoga bua', 'abhi samay kitna hai phupha', 'saal me kitne din hote hain bua', '600 minute kitne ghante hue batao phupha', '91 din kitne hafte hue batao bua', '30 inch cm mein kitna hoga batao phupha', '5 ton kilo mein kitna hota hai bua', '1750 ml litre mein kitna hoga batao phupha', '9 dozen kitne piece hote hain bua', 'alarm lagao subah 5 baje walk karna hai phupha', 'timer lagao 25 minute padhai ke liye bua', 'yaad dilao kal subah file bhejni hai phupha', 'sikka uchhalo batao bua', 'namaste kaise ho phupha', 'tumhara naam kya hai batao bua', 'awaz kam karo jaldi phupha', 'mic band karo jaldi bua', 'theme badlo dark karo jaldi phupha', 'bolna shuru karo jaldi bua', 'shabd ulta karo bharat ka phupha', 'bada akshar mein likho jaipur bua']

BLOCKED = ['note wala note superscript karo sangam', 'note wala note subscript karo sangam', 'note wala note footnote karo sangam', 'note wala note header karo sangam', 'note wala note footer karo sangam', 'note wala note bullet karo sangam', 'note wala note numbering karo sangam', 'note wala note spacing karo sangam', 'note wala note margins karo sangam', 'note wala note columns karo sangam', 'reminder wala reminder chime karo sangam', 'reminder wala reminder buzz karo sangam', 'reminder wala reminder beep karo sangam', 'reminder wala reminder glow karo sangam', 'reminder wala reminder wake karo sangam', 'reminder wala reminder ping karo sangam', 'aaj diesel ka daam kitna hai sangam', 'kal tez hawa chalegi kya sangam', 'ghutne dard hai konsi dawai lu sangam', 'interview me pehle kya bolu sangam', 'ek paheli banao sangam', 'ek jag paani kitne litre hota hai', 'mere wallet me kitne paise hain sangam', 'explain volcanoes sangam']


def test_answered_twins():
    for text in ANSWERED:
        assert p(text) is not None, text


def test_blocked_create_nothing():
    for text in BLOCKED:
        assert p(text) is None, text


def test_root_fixes_and_controls():
    assert p("macrame class 1800 mahina 6 mahine kul kitna bua") == {
        "command": "calculate", "expression": "(1800)*(6)"}
    assert p("annaprashan kharcha 12000 10 dost barabar "
             "hissa kitna phupha") == {
        "command": "divided_among", "amount": 12000.0, "people": 10}
    # Mixed filler tails answer in any order.
    assert p("ikebana class 3200 mahina 4 mahine kul kitna please bua")
    assert p("quilling class 1600 mahina 7 mahine kul kitna phupha please")
    # Vocative tail is filler, not title/text content.
    assert p("yaad dilao kal subah file bhejni hai phupha")["title"] == \
        "file bhejni hai"
    assert p("alarm lagao subah 5 baje walk karna hai phupha")["title"] == \
        "walk karna"
    assert p("bada akshar mein likho jaipur bua")["text"] == "jaipur"
    # ...but bua/phupha named as the word to write is content.
    assert p("bada akshar mein likho bua please")["text"] == "bua"
    assert p("bada akshar mein likho phupha please")["text"] == "phupha"
    # Date/voice jaldi/batao twins.
    assert p("kal din kya hoga bua") == {"command": "date", "offset_days": 1}
    assert p("bolna shuru karo jaldi bua") == {
        "command": "spoken_replies", "value": True}
    # Real creates still work (controls), incl. superscript
    # as ordinary note text and bua/phupha as people.
    assert p("note karo superscript karna hai")["command"] == "note"
    assert p("note karo bua ko phone karna hai")["command"] == "note"
    assert p("note karo phupha ko file bhejna hai")["command"] == "note"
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
    cases = ANSWERED + ["explain volcanoes sangam"]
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
