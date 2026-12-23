"""P51B81-B: b80 remaining "fifty out of hundred marks".

Probed before fix: the bare scale word was no number at all
("fifty out of hundred marks", "marks me 50 out of hundred",
"sau me se pachas marks", "fifty out of hundred kitna
percent/bacha" fell through, "fifty out of hundred in marks"
misread as a unit conversion) while "fifty out of one
hundred marks" / "sau jod pachas" answered; the explicit
got/percentage/attendance twins were digit-only ("i got
fifty out of hundred" fell through); Devanagari me-se marks
("सौ में से पचास नंबर") fell through; "hundred"/"sau"/
"hundred rupees" typed text / #VALUE! / read 0 in the JS
grid and documents extracted nothing, while "one hundred"/
"ek sau"/"सौ रुपये" counted. A bare scale is 1x the scale;
malformed doubles ("sau sau jod das") and bare ambiguous
out-of forms stay unguessed.
"""
import asyncio
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "mainfiles"))

from backend.data_analysis import _parse_number, parse_csv  # noqa: E402
from backend.document_capability import _PERCENT_RE, _money_spans  # noqa: E402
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


def test_fifty_out_of_hundred_marks():
    for text in ("fifty out of hundred marks",
                 "50 out of hundred marks",
                 "fifty out of a hundred marks",
                 "eighty five out of hundred marks",
                 "pachas out of sau marks",
                 "पचास out of सौ marks"):
        result = p(text)
        assert result is not None and result["command"] == \
            "calculate" and "/100)*100" in result["expression"], \
            (text, result)
    assert p("eighty five out of hundred marks")["expression"] \
        == "(85/100)*100"
    for text in ("marks me fifty out of hundred",
                 "marks me 50 out of hundred",
                 "fifty marks out of hundred",
                 "fifty out of hundred in marks",
                 "mere fifty out of hundred marks aaye",
                 "exam me fifty out of hundred",
                 "fifty/hundred marks",
                 "hundred me se fifty marks",
                 "fifty marks hundred me se",
                 "total marks hundred me fifty aaye",
                 "hundred marks me fifty aaye",
                 "sau me se pachas marks",
                 "pachas number sau me se",
                 "marks me pachas out of sau",
                 "सौ में से पचास नंबर",
                 "पचास नंबर सौ में से",
                 "मेरे पचास नंबर सौ में से आए",
                 "mere 50 marks 100 me se aaye",
                 "my 50 marks out of 100"):
        assert p(text) == {"command": "marks_percent",
                           "got": 50.0, "total": 100.0}, text
    assert "50" in _run("fifty out of hundred marks")["message"]
    # Bare/ambiguous and malformed forms stay unguessed.
    for text in ("fifty out of hundred",
                 "fifty out of hundred students",
                 "fifty out of hundred aaye",
                 "hundred me se fifty",
                 "fifty out of zero marks",
                 "marks me fifty out of zero",
                 "sau sau jod das",
                 "sau sau pachas plus 1",
                 "hundred hundred plus 1",
                 "hundred people", "sau ki kahani"):
        assert p(text) is None, text


def test_bare_scale_share_and_sums():
    for text, expr in [
            ("fifty out of hundred kitna percent",
             "(50/100)*100"),
            ("fifty out of hundred kitna bacha", "(100)-(50)"),
            ("hundred me se fifty kitna percent",
             "(50/100)*100"),
            ("hundred me se fifty kitna bacha", "(100)-(50)"),
            ("सौ में से पचास कितना बचा", "(100)-(50)"),
            ("सौ में से पचास कितना प्रतिशत", "(50/100)*100"),
            ("hundred ka aadha", "(100)/2"),
            ("half of hundred", "(100)/2"),
            ("hundred percent of 50", "(100/100)*50")]:
        result = p(text)
        assert result is not None and result["expression"] == \
            expr, (text, result)
    assert p("fifty plus hundred")["expression"] == "50 + 100"
    assert p("hundred plus fifty")["expression"] == "100 + 50"
    # A bare lakh/million is not a stated amount (b77 pin).
    assert p("lakh plus lakh") is None
    assert p("million plus million") is None


def test_got_percentage_attendance_word_forms():
    assert p("i got fifty out of hundred") == {
        "command": "marks_percent", "got": 50.0, "total": 100.0}
    assert p("scored eighty five out of hundred") == {
        "command": "marks_percent", "got": 85.0, "total": 100.0}
    assert p("percentage fifty out of hundred") == {
        "command": "calculate", "expression": "(50/100)*100"}
    for text in ("attendance fifty out of hundred",
                 "fifty present out of hundred",
                 "fifty out of hundred attendance"):
        assert p(text) == {"command": "attendance_pct",
                           "present": 50.0, "total": 100.0}, text
    assert p("i got fifty out of zero") is None


def test_bare_scale_all_surfaces():
    for text, value in [("hundred", 100.0), ("sau", 100.0),
                        ("सौ", 100.0), ("thousand", 1000.0),
                        ("lakh", 100000.0),
                        ("hundred rupees", 100.0),
                        ("a hundred rupees", 100.0),
                        ("sau rupaye", 100.0),
                        ("a lakh rupees", 100000.0),
                        ("rupees hundred", 100.0)]:
        assert _parse_number(text) == value, text
        assert _indian_number(text) == value, text
    assert _indian_number("hundred percent") == 1.0
    assert _indian_number("one hundred percent") == 1.0
    ds = parse_csv("naam,rashi\nram,hundred\ngeeta,sau")
    assert ds.columns[1].kind == "numeric"
    for text in ("hundred rupees", "sau rupaye",
                 "a lakh rupees", "rupees hundred",
                 "budget hundred rupees hai"):
        spans = [s[2] for s in _money_spans(text)]
        assert len(spans) == 1 and (
            "hundred" in spans[0] or "sau" in spans[0]
            or "lakh" in spans[0]), (text, spans)
    assert [s[2] for s in _money_spans(
        "hundred rupees aur fifty rupees")] == \
        ["hundred rupees", "fifty rupees"]
    assert _money_spans("hundred people") == []
    assert [m.group(0) for m in _PERCENT_RE.finditer(
        "hundred percent")] == ["hundred percent"]
    assert [m.group(0) for m in _PERCENT_RE.finditer(
        "one hundred percent")] == ["one hundred percent"]


def test_js_grid_counts_bare_scales():
    script = """
import { evaluateWorkbook, parseWorkbook } from './mainfiles/frontend/js/features/create/spreadsheet_core.js';
const cells={A1:{v:'hundred'},A2:{v:'sau'},A3:{v:'hundred rupees'},
A4:{v:'a lakh rupees'},A5:{v:'thousand'},B1:{v:'=SUM(A1:A5)'}};
const wb=parseWorkbook(JSON.stringify(
  {sangam_sheet:1,sheets:[{name:'Sheet1',cells}]}));
console.log(JSON.stringify(evaluateWorkbook(wb)[0]));
"""
    out = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        cwd=_ROOT, capture_output=True, text=True, timeout=30, check=False)
    assert out.returncode == 0, out.stderr
    vals = json.loads(out.stdout.strip().splitlines()[-1])
    assert vals["B1"] == 100 + 100 + 100 + 100000 + 1000
