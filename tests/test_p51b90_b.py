"""P51B90-B: rupees failure across chat/voice/Analyze.

Probed before fix: the rupaya/rupaiya spelling (how रुपया is
actually typed) counted nowhere — Analyze typed text, sheet
#VALUE!, documents extracted nothing, chat fell through —
while rupaye/rupees counted; "rupees 500" typed text while
"rupaye 500" / "rupees five hundred" counted; "500 rupees/-"
/ "500 rs/-" typed text / #VALUE! and documents kept only
part, "500 /- rupees" extracted as nothing, "₹500/- only"
kept only "₹500"; "aadha rupaya" / "dedh rupees" typed text
while documents/chat read them; chat "500/- + 200/-" fell
through and "calculate 500/- * 2" answered "cannot
calculate" while the word twin answered; voice "rupees
sign 500" / "rupee symbol 500" stayed words. Invoice /-
never before a digit, so "500/-2" stays division.
"""
import asyncio
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "mainfiles"))

from backend.data_analysis import _parse_number, parse_csv  # noqa: E402
from backend.document_capability import _money_spans  # noqa: E402
from backend.instant_commands import (  # noqa: E402
    parse_instant_command as p,
)
from backend.instant_commands import (
    run_instant_command,
)
from backend.spreadsheet import _indian_number  # noqa: E402
from backend.voice.dictation_cleanup import clean_dictation  # noqa: E402

_ROOT = Path(__file__).resolve().parents[1]


def test_rupaya_spelling_everywhere():
    for text, value in (("500 rupaya", 500.0),
                        ("paanch sau rupaya", 500.0),
                        ("ek rupaya", 1.0), ("do rupaya", 2.0),
                        ("500 rupaiya", 500.0),
                        ("paanch sau rupaiya", 500.0),
                        ("rupaya 500", 500.0),
                        ("aadha rupaya", 0.5),
                        ("dedh rupees", 1.5),
                        ("aadha rupye", None)):
        assert _parse_number(text) == value, text
        assert _indian_number(text) == value, text
        if value is not None:
            assert _money_spans(f"Price is {text} today.") == \
                [(9, 9 + len(text), text)], text
    ds = parse_csv("item,amount\npen,500 rupaya\nbook,200 rupaiya\n")
    assert ds.column_kind("amount") == "numeric"
    assert ds.numeric_values("amount") == [500.0, 200.0]


def test_rupees_first_and_invoice_slash_order():
    for text in ("rupees 500", "rupees 500 only", "500 rupees/-",
                 "500 rs/-", "500 rupees /-", "500 /- rupees",
                 "₹500/- only", "Rs. 500/- only",
                 "500 rupees/- only", "1 lakh rupees/-"):
        value = 100000.0 if "lakh" in text else 500.0
        assert _parse_number(text) == value, text
        assert _indian_number(text) == value, text
        assert _money_spans(f"Price is {text} today.") == \
            [(9, 9 + len(text), text)], text
    assert _money_spans("Price is 500/-only today.") == \
        [(9, 18, "500/-only")]
    # Guards: glued letters / bare words stay unguessed.
    assert _parse_number("500 rupeesx") is None
    assert _money_spans("500 rupeesx today") == []
    assert _parse_number("rupaya") is None


def test_chat_and_voice_rupees():
    for text, expr in (
            ("500/- + 200/-", "(500)+(200)"),
            ("500/- - 200/-", "(500)-(200)"),
            ("500/- * 2", "(500)*(2)"),
            ("calculate 500/- + 200/-", "(500)+(200)"),
            ("500 rs/- plus 200 rs/-", "(500)+(200)"),
            ("500 rupees/- plus 200 rupees/-", "(500)+(200)"),
            ("rupees 500 plus rupees 200", "(500)+(200)"),
            ("500 rupaya plus 200 rupaya", "(500)+(200)"),
            ("paanch sau rupaya jod do sau rupaya", "500+200"),
            ("ek rupaya plus ek rupaya", "(1)+(1)"),
            ("rupee sign 500 plus rupee sign 200", "(500)+(200)"),
            # /- before a digit is division, never invoice.
            ("500/-2", "(500)/(-2)")):
        result = p(text)
        assert result == {"command": "calculate",
                          "expression": expr}, (text, result)
    run = asyncio.run(run_instant_command(
        None, user_id="probe", text="calculate 500/- * 2"))
    assert "1000" in run["message"], run
    # Voice: sign/symbol forms convert; dictated rupaya words
    # stay words in the prompt and chat answers them.
    for spoken in ("rupees sign 500", "rupee symbol 500",
                   "rupee sign 500"):
        assert clean_dictation(spoken)["text"] == "₹500", spoken
    dictated = clean_dictation(
        "paanch sau rupaya jod do sau rupaya")["text"]
    assert p(dictated.lower()) == {
        "command": "calculate", "expression": "500+200"}


def test_js_grid_rupees():
    script = """
import { evaluateWorkbook, parseWorkbook } from './mainfiles/frontend/js/features/create/spreadsheet_core.js';
const cells={A1:{v:'500 rupaya'},A2:{v:'rupees 500'},
A3:{v:'500 rupees/-'},A4:{v:'aadha rupaya'},
B1:{v:'=SUM(A1:A4)'}};
const wb=parseWorkbook(JSON.stringify(
  {sangam_sheet:1,sheets:[{name:'Sheet1',cells}]}));
console.log(JSON.stringify(evaluateWorkbook(wb)[0]));
"""
    out = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        cwd=_ROOT, capture_output=True, text=True, timeout=30, check=False)
    assert out.returncode == 0, out.stderr
    vals = json.loads(out.stdout.strip().splitlines()[-1])
    assert vals["B1"] == 500 + 500 + 500 + 0.5
