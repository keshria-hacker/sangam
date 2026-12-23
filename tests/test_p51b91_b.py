"""P51B91-B: percent sums + dictated hundred compounds.

Probed before fix: chat "500 plus/minus/less 10%" and
"500 + 10%" / "500 - 10%" fell through, "calculate
500 + 10%" answered "cannot calculate", "500 + 18% gst"
fell through while word-plus GST answered, "500 after
10% discount" / "500 with 10% off" / "10% off on 500" /
"50 is what % of 500" fell through while increased-by,
discount-on and what-percent twins answered. Voice:
only "one hundred" was joined beside a maths word, so
"five hundred plus two hundred" dictated as
"Five 100+2 hundred" and "five hundred fifty plus ten"
as "Five hundred 50+10" — the sum was wrong before chat
saw it. Removing GST / plus-discount stay unguessed.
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


def test_amount_first_percent_sums():
    for text, expr in (
            ("500 plus 10 percent", "(500)+((10/100)*(500))"),
            ("500 plus 10%", "(500)+((10/100)*(500))"),
            ("500 + 10%", "(500)+((10/100)*(500))"),
            ("500+10%", "(500)+((10/100)*(500))"),
            ("calculate 500 + 10%", "(500)+((10/100)*(500))"),
            ("five hundred plus ten percent",
             "(500)+((10/100)*(500))"),
            ("500 minus 10 percent", "(500)-((10/100)*(500))"),
            ("500 - 10%", "(500)-((10/100)*(500))"),
            ("500-10%", "(500)-((10/100)*(500))"),
            ("what is 500 minus 10 percent",
             "(500)-((10/100)*(500))"),
            ("500 less 10 percent", "(500)-((10/100)*(500))"),
            ("500 less 10% discount", "(500)-((10/100)*(500))"),
            ("500 minus 10 percent discount",
             "(500)-((10/100)*(500))"),
            ("500 after 10 percent discount",
             "(500)-((10/100)*(500))"),
            ("500 after 10% off", "(500)-((10/100)*(500))"),
            ("what is 500 after 10 percent discount",
             "(500)-((10/100)*(500))"),
            ("500 with 10% off", "(500)-((10/100)*(500))"),
            ("10% off on 500", "(500)-((10/100)*(500))"),
            ("500 rs plus 10%", "(500)+((10/100)*(500))")):
        assert p(text) == {"command": "calculate",
                           "expression": expr}, text
    for text in ("500 + 18% gst", "500+18% gst",
                 "₹500 + 18% gst", "500 rupees plus 18% gst"):
        assert p(text) == {"command": "gst_calc", "rate": 18.0,
                           "amount": 500.0}, text
    assert p("50 is what % of 500") == {
        "command": "what_percent", "part": 50.0, "whole": 500.0}
    assert p("what % is 50 of 500") == {
        "command": "what_percent", "part": 50.0, "whole": 500.0}
    run = asyncio.run(run_instant_command(
        None, user_id="probe", text="500 + 18% gst"))
    assert "590" in run["message"], run
    # Guards: plain sums keep their shape; ambiguous and
    # GST-removal forms are never guessed.
    assert p("500 + 10") == {"command": "calculate",
                             "expression": "500 + 10"}
    assert p("500 plus 10 percent discount") is None
    assert p("remove 18% gst from 590") is None
    # P51B93-B: excluding-GST is explicit base price, now
    # answered gst_calc (was pinned unguessed here).
    assert p("500 excluding gst at 18%") == {
        "command": "gst_calc", "rate": 18.0, "amount": 500.0}


def test_dictated_hundred_compounds():
    for spoken, text in (
            ("five hundred plus two hundred", "500+200"),
            ("five hundred plus eighteen percent gst",
             "500+18% gst"),
            ("five hundred minus ten percent", "500-10%"),
            ("two hundred plus three hundred", "200+300"),
            ("five hundred fifty plus ten", "550+10"),
            ("five hundred and fifty plus ten", "550+10"),
            ("five hundred twenty five percent", "525%"),
            ("nine hundred ninety nine plus one", "999+1"),
            ("three hundred and sixty five plus one", "365+1"),
            ("five hundred squared", "500²"),
            ("ten plus five hundred", "10+500"),
            ("plus five hundred", "Plus 500"),
            ("calculate five hundred plus two hundred",
             "Calculate 500+200"),
            # No maths word: words stay words, as before.
            ("five hundred rupees", "Five hundred rupees"),
            ("five hundred and fifty", "Five hundred and fifty")):
        assert clean_dictation(spoken)["text"] == text, spoken
    # Dictated sum reaches chat and answers.
    dictated = clean_dictation(
        "five hundred plus eighteen percent gst")["text"]
    assert p(dictated) == {"command": "gst_calc", "rate": 18.0,
                           "amount": 500.0}


def test_js_voice_mirror_hundred_compounds():
    script = """
const fs = require('fs');
const src = fs.readFileSync(
  'mainfiles/frontend/js/features/voice/controller.js', 'utf8');
const start = src.indexOf('function cleanBrowserDictation');
const end = src.indexOf('\\nfunction startBrowserDictation');
eval(src.slice(start, end));
const cases = ['five hundred plus two hundred',
  'five hundred fifty plus ten',
  'five hundred and fifty plus ten',
  'nine hundred ninety nine plus one',
  'ten plus five hundred', 'five hundred rupees'];
console.log(JSON.stringify(cases.map(
  (c) => cleanBrowserDictation(c))));
"""
    out = subprocess.run(["node", "-e", script], cwd=_ROOT,
                         capture_output=True, text=True, timeout=30, check=False)
    assert out.returncode == 0, out.stderr
    assert json.loads(out.stdout.strip().splitlines()[-1]) == [
        "500+200", "550+10", "550+10", "999+1", "10+500",
        "Five hundred rupees"]
