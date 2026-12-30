"""P51B80-B: b79 remaining ka-pauna/sava, aadha-of, marks.

Probed before fix: "1 lakh ka pauna/sava", "100 ka
dedh/dhai/paune do", "aadha/pauna of 100", "100 ka teen
chauthai" fell through while "100 ka aadha" / "half of 100"
answered; "marks me 50 out of 100" and its word orders fell
through and "50 out of 100 in marks" was misread as a unit
conversion; "100 me se aadha kitna bacha" answered
(100)-(0.5), the fraction read absolute instead of as that
share of the whole. The same amount phrase typed text /
#VALUE! in Analyze/the sheet (JS grid read pauna/dedh/sava
lakh as 0 in SUM) and documents split "1 lakh ka pauna
rupees" into two smaller amounts.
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

_ROOT = Path(__file__).resolve().parents[1]


def _run(text):
    return asyncio.run(
        run_instant_command(None, user_id="probe", text=text))


def test_ka_fraction_and_aadha_of():
    for text, expr in [
            ("1 lakh ka pauna", "(100000)*0.75"),
            ("1 lakh ka sava", "(100000)*1.25"),
            ("100 ka dedh", "(100)*1.5"),
            ("100 ka dhai", "(100)*2.5"),
            ("100 ka paune do", "(100)*1.75"),
            ("100 ka sava do", "(100)*2.25"),
            ("1 lakh ka pauna kitna hota hai", "(100000)*0.75"),
            ("100 ka pauna hai", "(100)*0.75"),
            ("kitna hai 100 ka pauna", "(100)*0.75"),
            ("ek lakh ka pauna", "(100000)*0.75"),
            ("१ लाख का पौना", "(100000)*0.75"),
            ("100 का सवा", "(100)*1.25"),
            ("1 lakh ka teen chauthai", "(100000)*0.75"),
            ("100 ka ek chauthai", "(100)/4"),
            ("100 ka aadha hissa", "(100)/2"),
            ("100 ka half", "(100)/2"),
            ("100 ka three quarters", "(100)*0.75"),
            ("aadha of 100", "(100)/2"),
            ("pauna of 1 lakh", "(100000)*0.75"),
            ("sava of 100", "(100)*1.25"),
            ("chauthai of 100", "(100)/4"),
            ("three quarters of 1 lakh", "(100000)*0.75"),
            ("aadha hissa 100 ka", "(100)/2"),
            ("aadha 100 ka", "(100)/2"),
            ("1 lakh ka pauna plus 1 lakh ka sava",
             "(75000)+(125000)"),
            ("half of 100 plus half of 100", "(50)+(50)"),
            ("500 ka aadha plus 500 ka aadha", "(250)+(250)")]:
        result = p(text)
        assert result is not None and result["expression"] == \
            expr, (text, result)
    assert _run("1 lakh ka pauna")["message"] == \
        "(100000)*0.75 = 75000."
    # Existing shapes unchanged; nonsense stays unguessed.
    assert p("100 ka aadha")["expression"] == "(100)/2"
    assert p("half of 100")["expression"] == "(100)/2"
    assert p("100 aadha") is None
    assert p("dedh do lakh plus 1") is None


def test_fraction_part_is_share_of_whole():
    for text, expr in [
            ("100 me se aadha kitna bacha", "(100)-(50)"),
            ("100 mein se pauna kitna bacha", "(100)-(75)"),
            ("1 lakh me se pauna bacha", "(100000)-(75000)"),
            ("aadha out of 100 kitna percent", "(50/100)*100"),
            ("100 me se aadha kitna", "(100)*0.5"),
            ("100 me se pauna", "(100)*0.75")]:
        result = p(text)
        assert result is not None and result["expression"] == \
            expr, (text, result)


def test_marks_context_word_orders():
    for text in ("marks me 50 out of 100",
                 "marks mein 50 out of 100",
                 "marks me 50/100",
                 "marks: 50 out of 100",
                 "my marks 50 out of 100",
                 "exam me 50 out of 100",
                 "exam me 50 marks out of 100 aaye",
                 "in marks 50 out of 100",
                 "mere 50 out of 100 marks aaye",
                 "50 marks out of 100",
                 "50 number out of 100",
                 "50 out of 100 in marks",
                 "50 out of 100 in exam",
                 "50 out of 100 marks aaye",
                 "50 out of 100 number aaye",
                 "50 out of 100 score",
                 "50/100 marks",
                 "100 me se 50 marks",
                 "50 marks 100 me se",
                 "50 marks mile 100 me se",
                 "total marks 100 me 50 aaye",
                 "100 marks me 50 aaye",
                 "marks me fifty out of one hundred"):
        result = p(text)
        assert result == {"command": "marks_percent",
                          "got": 50.0, "total": 100.0}, \
            (text, result)
    assert "50" in _run("marks me 50 out of 100")["message"]
    # Bare/ambiguous forms stay unguessed; zero total refuses.
    for text in ("50 out of 100", "50 out of 100 students",
                 "50 out of 100 aaye", "marks in my story",
                 "marks me 50 out of 0"):
        assert p(text) is None, text


def test_amount_phrase_all_surfaces():
    for text, value in [("1 lakh ka pauna", 75000.0),
                        ("1 lakh ka sava", 125000.0),
                        ("100 ka dedh", 150.0),
                        ("aadha of 100", 50.0),
                        ("pauna of 1 lakh", 75000.0),
                        ("aadha hissa 100 ka", 50.0),
                        ("ek lakh ka pauna rupaye", 75000.0),
                        ("१ लाख का पौना", 75000.0)]:
        assert _parse_number(text) == value, text
        assert _indian_number(text) == value, text
    ds = parse_csv("naam,rashi\nram,1 lakh ka pauna\n"
                   "geeta,1 lakh ka sava")
    assert ds.columns[1].kind == "numeric"
    for text in ("1 lakh ka pauna rupees",
                 "budget 1 lakh ka pauna hai",
                 "aadha of 1 lakh rupees",
                 "teen chauthai of 1 lakh rupees",
                 "१ लाख का पौना"):
        spans = [s[2] for s in _money_spans(text)]
        assert len(spans) == 1 and "pauna" in spans[0] or \
            "aadha" in spans[0] or "chauthai" in spans[0] or \
            "पौना" in spans[0], (text, spans)
    assert [s[2] for s in _money_spans(
        "1 lakh ka pauna aur 2 lakh ka sava")] == \
        ["1 lakh ka pauna", "2 lakh ka sava"]


def test_js_grid_counts_fraction_amounts():
    script = """
import { evaluateWorkbook, parseWorkbook } from './mainfiles/frontend/js/features/create/spreadsheet_core.js';
const cells={A1:{v:'1 lakh ka pauna'},A2:{v:'aadha of 100'},
A3:{v:'pauna lakh'},A4:{v:'100 ka sava'},A5:{v:'dedh lakh'},
A6:{v:'sava lakh'},A7:{v:'paune lakh'},B1:{v:'=SUM(A1:A7)'}};
const wb=parseWorkbook(JSON.stringify(
  {sangam_sheet:1,sheets:[{name:'Sheet1',cells}]}));
console.log(JSON.stringify(evaluateWorkbook(wb)[0]));
"""
    out = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        cwd=_ROOT, capture_output=True, text=True, timeout=30, check=False)
    assert out.returncode == 0, out.stderr
    vals = json.loads(out.stdout.strip().splitlines()[-1])
    assert vals["B1"] == 75000 + 50 + 75000 + 125 + 150000 \
        + 125000 + 75000
