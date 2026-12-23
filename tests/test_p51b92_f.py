"""P51B92-F features/documents + docs/structure + tabs/journeys.

Array constants {1,2;3,4} were #VALUE! in both sheet engines
(SUM({1,2}) included) although Excel/LibreOffice calculate
them. They now parse (constants only, ragged #VALUE!), spill
bare, logicals count in aggregates while text is ignored
(LibreOffice-verified), errors propagate, and XLSX/ODS export
calculates in LibreOffice (ODS {1;2|3;4} spelling both ways).
Docs re-based to batches 1-91 / b1324c4f4 / 949 MD.
Tabs/journeys live results are in P51B92-F.md.
"""
import io
import json
import os
import re
import subprocess
import sys
import zipfile
from pathlib import Path

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _wb(cells):
    from backend.spreadsheet import normalize_workbook
    return normalize_workbook({"sangam_sheet": 1, "active": 0,
        "sheets": [{"name": "Sheet1", "cells": cells}]})


def _vals(cells):
    from backend.spreadsheet import evaluate_workbook
    return evaluate_workbook(_wb(cells))[0]


def _val(formula):
    return _vals({"A1": {"v": formula}})["A1"]


def test_array_constants_calculate():
    assert _val("=SUM({1,2})") == 3  # was #VALUE!
    assert _val("=SUM({1;2})") == 3
    assert _val("=SUM({1,2;3,4})") == 10
    assert _val("=INDEX({10,20;30,40},2,1)") == 30
    assert _val("=SUMPRODUCT({1,2},{3,4})") == 11
    assert _val("=SUM({1,2}*{3,4})") == 11
    assert _val("=ROWS({1,2;3,4})") == 2
    assert _val("=COLUMNS({1,2;3,4})") == 2
    assert _val('=TEXTJOIN(",",TRUE,{"राम","श्याम"})') == "राम,श्याम"
    assert _val('=ARRAYTOTEXT({1,2;3,4},1)') == "{1,2;3,4}"


def test_array_constant_semantics_lo_verified():
    # LibreOffice Calc: SUM({1,"a",TRUE})=2, COUNT=2,
    # SUM({1,"2"})=1 (text ignored), AND text is an error.
    assert _val('=SUM({1,"a",TRUE})') == 2
    assert _val('=COUNT({1,"a",TRUE})') == 2
    assert _val('=SUM({1,"2"})') == 1
    assert _val("=AVERAGE({2,TRUE})") == 1.5
    assert _val("=SUM({-1,2})") == 1
    assert _val("=SUM(--{TRUE,FALSE})") == 1
    assert _val("=LET(x,{1,TRUE},SUM(x))") == 2
    assert _val('=AND({TRUE,"a"})') == "#VALUE!"
    assert _val("=MAX({1,#N/A})") == "#N/A"
    assert _val("=COUNT({1,#N/A})") == "#N/A"
    assert _val("=SUM({1,2;3})") == "#VALUE!"  # ragged
    assert _val("=SUM({})") == "#VALUE!"
    assert _val("=SUM({B1,2})") == "#VALUE!"  # constants only


def test_array_constant_spills_bare():
    vals = _vals({"A1": {"v": "={1,2;3,4}"}})
    assert vals == {"A1": 1, "B1": 2, "A2": 3, "B2": 4}


def test_array_constant_export_spellings():
    from backend.document import odf_formula_to_excel
    from backend.spreadsheet import excel_formula_to_odf, export_ods, export_xlsx
    assert excel_formula_to_odf("=SUM({1,2;3,4})") == \
        "of:=SUM({1;2|3;4})"
    assert odf_formula_to_excel("of:=SUM({1;2|3;4})") == \
        "=SUM({1,2;3,4})"
    wb = _wb({"A1": {"v": "=SUM({1,2;3,4})"}})
    with zipfile.ZipFile(io.BytesIO(export_xlsx(wb))) as z:
        text = "".join(z.read(n).decode("utf-8", "ignore")
                       for n in z.namelist() if n.endswith(".xml"))
    assert "SUM({1,2;3,4})" in text
    with zipfile.ZipFile(io.BytesIO(export_ods(wb)[0])) as z:
        text = z.read("content.xml").decode("utf-8", "ignore")
    assert "SUM({1;2|3;4})" in text


def test_js_grid_matches_array_constants():
    script = """
import { evaluateWorkbook, parseWorkbook } from './mainfiles/frontend/js/features/create/spreadsheet_core.js';
const cells={A1:{v:'=SUM({1,2;3,4})'},A2:{v:'=SUM({1,"a",TRUE})'},
A3:{v:'=INDEX({10,20;30,40},2,1)'},A4:{v:'=AND({TRUE,"a"})'},
A5:{v:'=COUNT({1,#N/A})'},A6:{v:'={5,6}'}};
const wb=parseWorkbook(JSON.stringify(
  {sangam_sheet:1,sheets:[{name:'Sheet1',cells}]}));
console.log(JSON.stringify(evaluateWorkbook(wb)[0]));
"""
    out = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        cwd=_ROOT, capture_output=True, text=True, timeout=30, check=False)
    assert out.returncode == 0, out.stderr
    vals = json.loads(out.stdout.strip().splitlines()[-1])
    assert vals["A1"] == 10 and vals["A2"] == 2
    assert vals["A3"] == 30 and vals["A4"] == "#VALUE!"
    assert vals["A5"] == "#N/A"
    assert vals["A6"] == 5 and vals["B6"] == 6


def test_docs_current_to_batch91():
    # Suite Y1 re-pin: per-batch doc literals expired at the
    # development-one freeze (deleted batch records are history,
    # never re-added). Durable current-truth invariants only.
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    def read(rel):
        return (root / rel).read_text(encoding="utf-8")
    state = read("docs/planning/CURRENT_STATE.md")
    assert "development-one" in state
    assert "729 Implemented / 4 Partially / 0 Not implemented of 733" in state
    assert "454,508 / 455,000" in state
    assert "No push" in state and "no ZIP" in state
    index = read("docs/README.md")
    assert "729 Implemented / 4 Partially" in index
    assert "planning/CURRENT_STATE.md" in index
    assert "Where things live" in index
    links = read("docs/planning/ALL_GIVEN_LINKS.md")
    nums = [int(n) for n in re.findall(r"^\|\s*(\d+)\s*\|", links, re.M)]
    assert nums == list(range(1, 123))
    for rel in ("README.md", "ARCHITECTURE.md",
                "docs/planning/HANDOVER.md"):
        assert "Sangam" in read(rel), rel
