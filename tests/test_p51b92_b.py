"""P51B92-B: GST-inclusive extraction, verb percent sums,
dictated thousand/lakh/crore compounds.

Probed before fix: "590 including 18% gst" answered
gst_calc total 696.2 — GST already inside was added again;
"590 including gst at 18%" / "590 gst included at 18%" /
"500 inclusive of 18% gst" fell through while "gst
included 590 at 18%" worked. "add 10% to 500",
"subtract/deduct/remove 10% from 500", "take 10% off 500"
and "add 18% gst to five hundred" fell through. Voice:
"five thousand minus two thousand" dictated "Five
thousand minus 2 thousand" and "one thousand five
hundred plus two hundred" dictated "One thousand
500+200" — wrong before chat saw it.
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


def test_gst_inclusive_extracts_not_adds():
    for text, amount in (
            ("590 including 18% gst", 590.0),
            ("1000 including 18 percent gst", 1000.0),
            ("500 inclusive of 18% gst", 500.0),
            ("590 including gst at 18%", 590.0),
            ("590 including gst 18%", 590.0),
            ("590 gst included at 18%", 590.0),
            ("590 with gst included at 18%", 590.0)):
        assert p(text) == {"command": "gst_reverse",
                           "rate": 18.0, "amount": amount}, text
    run = asyncio.run(run_instant_command(
        None, user_id="probe", text="590 including 18% gst"))
    assert "500 plus GST 90" in run["message"], run
    # Adding forms keep adding; removal stays unguessed.
    assert p("500 with 18% gst") == {
        "command": "gst_calc", "rate": 18.0, "amount": 500.0}
    assert p("remove 18% gst from 590") is None


def test_verb_percent_sums():
    for text, expr in (
            ("add 10% to 500", "(500)+((10/100)*(500))"),
            ("add 10 percent to five hundred",
             "(500)+((10/100)*(500))"),
            ("subtract 10% from 500", "(500)-((10/100)*(500))"),
            ("deduct 10 percent from five hundred",
             "(500)-((10/100)*(500))"),
            ("remove 10% from 500", "(500)-((10/100)*(500))"),
            ("take 10% off 500", "(500)-((10/100)*(500))"),
            ("take 10 percent off five hundred",
             "(500)-((10/100)*(500))")):
        assert p(text) == {"command": "calculate",
                           "expression": expr}, text
    for text in ("add 18% gst to five hundred",
                 "add gst 18% to five hundred",
                 "add 18 percent gst to 500"):
        assert p(text) == {"command": "gst_calc", "rate": 18.0,
                           "amount": 500.0}, text
    assert p("add 10% discount to 500") is None


def test_dictated_scale_compounds():
    for spoken, text in (
            ("two thousand plus five hundred", "2000+500"),
            ("five thousand minus two thousand", "5000-2000"),
            ("one lakh plus fifty thousand", "100000+50000"),
            ("two lakh fifty thousand plus ten", "250000+10"),
            ("one thousand five hundred plus two hundred",
             "1500+200"),
            ("twenty five thousand plus five thousand",
             "25000+5000"),
            ("three crore plus five lakh", "30000000+500000"),
            ("one hundred thousand plus five", "100000+5"),
            ("ten plus five thousand", "10+5000"),
            ("five thousand percent", "5000%"),
            # No maths word: words stay words, as before.
            ("five thousand rupees", "Five thousand rupees"),
            ("one lakh rupees", "One lakh rupees")):
        assert clean_dictation(spoken)["text"] == text, spoken
    dictated = clean_dictation(
        "two lakh fifty thousand plus ten")["text"]
    assert p(dictated) == {"command": "calculate",
                           "expression": "250000+10"}


def test_js_voice_mirror_scale_compounds():
    script = """
const fs = require('fs');
const src = fs.readFileSync(
  'mainfiles/frontend/js/features/voice/controller.js', 'utf8');
const start = src.indexOf('function cleanBrowserDictation');
const end = src.indexOf('\\nfunction startBrowserDictation');
eval(src.slice(start, end));
const cases = ['two thousand plus five hundred',
  'five thousand minus two thousand',
  'two lakh fifty thousand plus ten',
  'one thousand five hundred plus two hundred',
  'five thousand rupees'];
console.log(JSON.stringify(cases.map(
  (c) => cleanBrowserDictation(c))));
"""
    out = subprocess.run(["node", "-e", script], cwd=_ROOT,
                         capture_output=True, text=True, timeout=30, check=False)
    assert out.returncode == 0, out.stderr
    assert json.loads(out.stdout.strip().splitlines()[-1]) == [
        "2000+500", "5000-2000", "250000+10", "1500+200",
        "Five thousand rupees"]
