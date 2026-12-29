"""P51B93-B: split-into-parts, apply/give discount, GST
excluding/how-much/remove/without/base-price, voice into guard.

Probed before fix: "split 500 into 4 parts" / "500 divided
into 4 equal parts" / bare "500 into 4 parts" fell through
while split-among answered; dictated "split five hundred
into four parts" was corrupted to "Split 500x4 parts" by
the Indian-English into-multiply rule. "apply/give 10%
discount to/on 500", "500 excluding gst at 18%", "how much
gst on 500 at 18 percent", "remove gst from 590 at 18%",
"590 without gst at 18%" and "base price of 590 including
18% gst" fell through while their twins answered.
"""
import asyncio
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "mainfiles"))

from backend.instant_commands import (  # noqa: E402
    parse_instant_command as p,
)
from backend.instant_commands import (
    run_instant_command,
)
from backend.voice.dictation_cleanup import clean_dictation  # noqa: E402

_ROOT = Path(__file__).resolve().parents[1]


def test_split_into_parts():
    for text in ("500 into 4 parts", "divide 500 into 4 parts",
                 "split 500 into 4", "split five hundred into "
                 "four parts", "500 divided into 4 equal parts",
                 "share five hundred among four people",
                 "Split 500 among 4 parts"):
        assert p(text) == {"command": "calculate",
                           "expression": "(500)/(4)"}, text
    run = asyncio.run(run_instant_command(
        None, user_id="probe", text="split 500 into 4 parts"))
    assert "= 125" in run["message"], run
    # Numeric share-among keeps its structured command; bare
    # into stays Indian-English multiplication.
    assert p("share 500 among 4") == {
        "command": "divided_among", "amount": 500.0, "people": 4}
    assert p("500 into 4") == {"command": "calculate",
                               "expression": "(500)*(4)"}


def test_apply_give_discount_and_gst_forms():
    for text in ("apply 10% discount to 500",
                 "give 10 percent discount on five hundred"):
        assert p(text) == {"command": "calculate", "expression":
                           "(500)-((10/100)*(500))"}, text
    for text, amount in (("500 excluding gst at 18%", 500.0),
                         ("500 exclusive of 18% gst", 500.0),
                         ("500 excluding 18% gst", 500.0),
                         ("how much gst on 500 at 18 percent", 500.0)):
        assert p(text) == {"command": "gst_calc", "rate": 18.0,
                           "amount": amount}, text
    for text in ("remove gst from 590 at 18%",
                 "590 without gst at 18%",
                 "base price of 590 including 18% gst"):
        assert p(text) == {"command": "gst_reverse", "rate": 18.0,
                           "amount": 590.0}, text
    # Rate-first removal stays unguessed (P51B92-B pin).
    assert p("remove 18% gst from 590") is None


def test_dictated_split_into_not_multiplied():
    for spoken, text in (
            ("split five hundred into four parts",
             "Split 500 among 4 parts"),
            ("divide five hundred into four",
             "Divide 500 among 4"),
            ("five hundred into four parts", "500 into 4 parts"),
            ("five into four", "5×4"),
            ("five hundred into four", "500×4")):
        assert clean_dictation(spoken)["text"] == text, spoken
    dictated = clean_dictation(
        "split five hundred into four parts")["text"]
    assert p(dictated) == {"command": "calculate",
                           "expression": "(500)/(4)"}
    for spoken in ("apply ten percent discount to five hundred",
                   "five hundred excluding gst at eighteen percent",
                   "how much gst on five hundred at eighteen percent"):
        assert p(clean_dictation(spoken)["text"]) is not None, spoken


def test_js_mirrors():
    script = """
const fs = require('fs');
const src = fs.readFileSync(
  'mainfiles/frontend/js/features/voice/controller.js', 'utf8');
const start = src.indexOf('function cleanBrowserDictation');
const end = src.indexOf('\\nfunction startBrowserDictation');
eval(src.slice(start, end));
const cases = ['split five hundred into four parts',
  'five hundred into four parts', 'five into four'];
console.log(JSON.stringify(cases.map(
  (c) => cleanBrowserDictation(c))));
"""
    out = subprocess.run(["node", "-e", script], cwd=_ROOT,
                         capture_output=True, text=True, timeout=30, check=False)
    assert out.returncode == 0, out.stderr
    assert json.loads(out.stdout.strip().splitlines()[-1]) == [
        "Split 500 among 4 parts", "500 into 4 parts", "5×4"]
    stubs = """
globalThis.localStorage = { getItem: () => null, setItem: () => {},
  removeItem: () => {} };
globalThis.window = { addEventListener() {}, location: { hostname: 'localhost', port: '8001' } };
globalThis.document = { dispatchEvent: () => {}, addEventListener: () => {},
  createElement: () => ({ set innerHTML(v) { this.value = v; }, value: '' }),
  getElementById: () => null, querySelector: () => null };
"""
    script = stubs + """
const m = await import('./mainfiles/frontend/js/features/chat/instant_commands.js');
console.log(JSON.stringify([
  'split 500 into 4 parts', '500 into 4 parts',
  'apply 10% discount to 500', '500 excluding gst at 18%',
  'how much gst on 500 at 18 percent',
  'remove gst from 590 at 18%', '590 without gst at 18%',
  'base price of 590 including 18% gst',
  'explain gravity'].map((t) => m.isInstantCandidate(t))));
"""
    out = subprocess.run(
        ["node", "--input-type=module", "-e", script], cwd=_ROOT,
        capture_output=True, text=True, timeout=30, check=False)
    assert out.returncode == 0, out.stderr
    assert json.loads(out.stdout.strip().splitlines()[-1]) == \
        [True] * 8 + [False]
