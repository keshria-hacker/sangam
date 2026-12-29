"""P51B120-B: fresh chat/voice sweep twins + hijacks.

Probe (120 phrases, Hinglish + English, sir/madam
vocative and mixed please/dost/yaar+sir/madam tails,
new everyday nouns) found 3 of 96 intended answered
(all with sir/madam polluting reminder/alarm/case
titles), 16 hijacks (note/reminder italic/underline/
colour/checklist/pdf/email/whatsapp/undo/redo/
publish/repeat/assign saved as creates; root guards
extended both grammars), and every other sir/madam-
tail twin falling through (sir/madam is polite filler
like didi/bhaiya/dost/bhai/yaar; root tail strip +
title strip). Four date/voice jaldi/batao twins also
fell through. Rest were fresh money-noun twins. After
fix 96/120; the remaining 24 are blocked below.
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

ANSWERED = ['judo class 1200 mahina 7 mahine kul kitna sir', 'kung fu class 1400 mahina 6 mahine kul kitna madam', 'salsa class 2000 mahina 5 mahine kul kitna please sir', 'ballet class 2500 mahina 4 mahine kul kitna madam please', 'skating class 900 mahina 8 mahine kul kitna sir', 'swimming pool 1800 mahina 6 mahine kul kitna madam', 'archery class 1600 mahina 3 mahine kul kitna dost sir', 'gymnastics class 1100 mahina 9 mahine kul kitna yaar madam', 'bhel wala 400 roz 20 din kul kitna sir', 'pakoda wala 500 roz 10 din kul kitna hua madam', 'jalebi wala 300 roz 15 din kul kitna sir', 'lassi wala 700 roz 5 din kul kitna dena madam', 'shikanji wala 350 roz 12 din kul kitna sir', 'poha wala 450 roz 8 din kul kitna madam', 'khichdi wala 550 roz 6 din kul kitna dena please sir', 'welder 900 ghanta 4 ghante kul kitna sir', 'fitter 650 ghanta 6 ghante kul kitna madam', 'turner 750 ghanta 5 ghante kul kitna sir', 'operator 600 ghanta 7 ghante kul kitna madam', 'register 120 ka 6 register kul kitna sir', 'envelope 5 ka 50 envelope kul kitna madam', 'stamp 10 ka 30 stamp kul kitna sir', 'battery 45 ka 8 battery kul kitna madam', 'torch 350 ka 3 torch kul kitna please sir', 'umbrella 450 ka 2 umbrella kul kitna madam', 'raincoat 700 ka 2 raincoat kul kitna sir', 'socks 80 ka 6 socks kul kitna madam', 'candle 20 ka 12 candle kul kitna sir', 'chiku 150 dozen 2 dozen kul kitna sir', 'imli 90 dozen 3 dozen kul kitna madam', 'ber 70 dozen 4 dozen kul kitna sir', 'gajar 40 kilo 5 kilo kul kitna hua madam', 'sem 80 kilo 3 kilo kul kitna sir', 'beans 90 kilo 2 kilo kul kitna dena madam', 'patta gobhi 30 kilo 4 kilo kul kitna sir', 'kaddu 35 kilo 6 kilo kul kitna madam', 'shakarkand 50 kilo 3 kilo kul kitna sir', 'surajmukhi tel 160 litre 5 litre kul kitna madam', 'nariyal paani 60 litre 4 litre kul kitna sir', 'ganne ka ras 80 litre 3 litre kul kitna madam', 'aam panna 90 litre 3 litre kul kitna sir', 'mutual fund 7000 mahina saal kul kitna sir', 'lic 2000 mahina saal kul kitna madam', 'boat bhada 300 aana jaana kul kitna sir', 'cycle bhada 100 aana jaana kul kitna madam', 'helicopter bhada 9000 aana jaana kul kitna please sir', 'reunion kharcha 9600 8 dost barabar hissa kitna madam', 'farewell kharcha 7000 7 dost barabar hissa kitna sir', 'griha pravesh kharcha 18000 9 dost barabar hissa kitna madam', 'sandal 900 discount 30 percent dena kitna sir', 'belt 500 discount 15 percent dena kitna madam', 'wallet 800 discount 10 percent dena kitna sir', 'goggles 1200 par 25 percent chhoot ke baad kitna madam', 'watch 3000 par 20 percent chhoot ke baad kitna sir', 'cooler 15000 10 mahine kist har mahina kitna madam', 'geyser 12000 6 mahine kist har mahina kitna sir', 'printer 18000 9 mahine emi mahina kitna padega madam', 'monitor 21000 7 mahine emi mahina kitna padega sir', 'tractor petrol 40 litre 320 km chali mileage kitna sir', 'minibus petrol 30 litre 270 km chali mileage kitna madam', 'exam fees 9000 saal mahina hisaab kitna sir', 'activity fees 12000 saal mahina hisaab kitna madam', '84 aur 60 ka mahattam samapvartak kitna hai sir', '24 aur 36 ka laghuttam samapvartya kitna hai madam', '97 abhajya sankhya hai kya batao sir', 'marks 540 kul 800 percent kitna bana batao madam', 'trikon ke kon 40 70 teesra kon kitna hoga sir', '45 percent 800 ka kitna hoga batao madam', '1 se 50 tak jod kitna hoga sir', 'vritt paridhi trijya 7 kitni hogi batao madam', 'average nikalo 15 25 35 ka sir', '784 ka vargmool kitna hai batao madam', '23 ka varg kitna hota hai batao sir', '7 ka ghan kitna hota hai batao madam', 'parso date kya hogi sir', 'aaj din kya hai batao madam', 'abhi time kitna hai sir', 'saal me kitne hafte hote hain madam', '360 minute kitne ghante hue batao sir', '91 din kitne hafte hue batao madam', '20 inch cm mein kitna hoga batao sir', '5 ton kilo mein kitna hota hai madam', '250 ml litre mein kitna hoga batao sir', '6 dozen kitne piece hote hain madam', 'alarm lagao subah 6 baje padhna hai sir', 'timer lagao 15 minute dhyaan ke liye madam', 'yaad dilao kal sham bazaar jana hai sir', 'sikka uchhalo batao madam', 'namaste kaise ho sir', 'tumhara naam kya hai batao madam', 'awaz tez karo jaldi sir', 'mic chalu karo jaldi madam', 'theme badlo light karo jaldi sir', 'bolna band karo jaldi madam', 'shabd ulta karo bharat ka sir', 'bada akshar mein likho sangam madam']

BLOCKED = ['note wala note italic karo sangam', 'note wala note underline karo sangam', 'note wala note colour karo sangam', 'note wala note checklist karo sangam', 'note wala note pdf karo sangam', 'note wala note email karo sangam', 'note wala note whatsapp karo sangam', 'note wala note undo karo sangam', 'note wala note redo karo sangam', 'note wala note publish karo sangam', 'reminder wala reminder italic karo sangam', 'reminder wala reminder repeat karo sangam', 'reminder wala reminder assign karo sangam', 'reminder wala reminder email karo sangam', 'reminder wala reminder whatsapp karo sangam', 'reminder wala reminder undo karo sangam', 'aaj platinum ka daam kitna hai sangam', 'parso baarish hogi kya sangam', 'kamar dard hai konsi dawa lu sangam', 'stage par kya bolu sangam', 'ek ghazal likho sangam', 'ek matka paani kitne litre hota hai', 'mere jeb me kitne paise hain sangam', 'explain friction sangam']



def test_answered_twins():
    for text in ANSWERED:
        assert p(text) is not None, text


def test_blocked_create_nothing():
    for text in BLOCKED:
        assert p(text) is None, text


def test_root_fixes_and_controls():
    assert p("judo class 1200 mahina 7 mahine kul kitna sir") == {
        "command": "calculate", "expression": "(1200)*(7)"}
    assert p("reunion kharcha 9600 8 dost barabar hissa kitna madam") == {
        "command": "divided_among", "amount": 9600.0, "people": 8}
    # Mixed filler tails answer in any order.
    assert p("salsa class 2000 mahina 5 mahine kul kitna please sir")
    assert p("ballet class 2500 mahina 4 mahine kul kitna madam please")
    # Vocative tail is filler, not title/text content.
    assert p("yaad dilao kal sham bazaar jana hai sir")["title"] == \
        "bazaar jana hai"
    assert p("alarm lagao subah 6 baje padhna hai sir")["title"] == "padhna"
    assert p("bada akshar mein likho sangam madam")["text"] == "sangam"
    # ...but sir/madam named as the word to write is content.
    assert p("bada akshar mein likho sir please")["text"] == "sir"
    assert p("bada akshar mein likho madam please")["text"] == "madam"
    # Date/voice jaldi/batao twins.
    assert p("aaj din kya hai batao madam") == {"command": "date"}
    assert p("bolna band karo jaldi madam") == {
        "command": "spoken_replies", "value": False}
    # Real creates still work (controls), incl. italic
    # as ordinary note text and sir/madam as people.
    assert p("note karo italic karna hai")["command"] == "note"
    assert p("note karo sir ko phone karna hai")["command"] == "note"
    assert p("note karo madam ko file bhejna hai")["command"] == "note"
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
    cases = ANSWERED + ["explain friction sangam"]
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
