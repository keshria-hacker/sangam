"""P51B93-F features/documents + docs/structure + tabs/journeys.

Whole-column/row references (SUM(A:A), SUM(1:1), $A:$B, $1:$2,
Sheet!A:A) were #VALUE! in both sheet engines although imported
Excel/LibreOffice sheets use them everywhere (LibreOffice-verified
SUM(A:A)=3, SUM(1:1) row total, COUNT(A:A)=2). They now calculate
within Sangam's grid (5000 rows x 200 cols), INDIRECT("A:A") works,
fill/insert/delete shift them like Excel, and XLSX/ODS exports
recalculate in LibreOffice (ODS [.A:.A] / [.1:.1] spelling).
Docs re-based to batches 1-92 / 2375ee9b1 / 954 MD.
Tabs/journeys live results are in P51B93-F.md.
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

_BASE = {"A1": {"v": 1}, "A2": {"v": 2},
         "B1": {"v": 10}, "B2": {"v": 20}}


def _wb(cells):
    from backend.spreadsheet import normalize_workbook
    return normalize_workbook({"sangam_sheet": 1, "active": 0,
        "sheets": [{"name": "Sheet1", "cells": cells}]})


def _val(formula):
    from backend.spreadsheet import evaluate_workbook
    cells = dict(_BASE, D5={"v": formula})
    return evaluate_workbook(_wb(cells))[0]["D5"]


def test_whole_column_row_calculate():
    assert _val("=SUM(A:A)") == 3  # was #VALUE!
    assert _val("=SUM(1:1)") == 11
    assert _val("=SUM($A:$B)") == 33
    assert _val("=SUM($1:$2)") == 33
    assert _val("=COUNT(A:A)") == 2
    assert _val("=SUM(B:A)") == 33
    assert _val("=SUM(2:1)") == 33
    assert _val("=SUM(a:a)") == 3
    assert _val("=SUM(Sheet1!A:A)") == 3
    assert _val("=SUM('Sheet1'!1:1)") == 11
    assert _val("=VLOOKUP(2,A:B,2,FALSE)") == 20
    assert _val("=SUMIF(A:A,\">1\",B:B)") == 20
    assert _val("=ROWS(A:A)") == 5000
    assert _val("=COLUMNS(1:1)") == 200


def test_whole_indirect_and_bounds():
    assert _val("=SUM(INDIRECT(\"A:A\"))") == 3
    assert _val("=SUM(INDIRECT(\"1:1\"))") == 11
    assert _val("=SUM(XFD:XFD)") == "#REF!"  # past Sangam grid
    assert _val("=SUM(0:0)") == "#REF!"
    assert _val("=SUM(A:1)") == "#REF!"
    assert _val("=SUM(1:A)") == "#REF!"
    # 3 whole columns exceed the 10,000-cell range cap honestly.
    assert _val("=SUM(A:C)") == "#VALUE!"
    assert str(_val("=1+")).startswith("#")  # truncated, no crash


def test_whole_export_spellings():
    from backend.document import odf_formula_to_excel
    from backend.spreadsheet import (excel_formula_to_odf,
                                     export_ods, export_xlsx)
    assert excel_formula_to_odf("=SUM(A:A)") == "of:=SUM([.A:.A])"
    assert excel_formula_to_odf("=SUM(1:1)") == "of:=SUM([.1:.1])"
    assert excel_formula_to_odf("=SUM($A:$B)") == \
        "of:=SUM([.$A:.$B])"
    assert excel_formula_to_odf("=SUM(Sheet1!A:A)") == \
        "of:=SUM([$Sheet1.A:.A])"
    assert odf_formula_to_excel("of:=SUM([.A:.A])") == "=SUM(A:A)"
    assert odf_formula_to_excel("of:=SUM([.$1:.$2])") == \
        "=SUM($1:$2)"
    wb = _wb(dict(_BASE, D5={"v": "=SUM(A:A)"}))
    with zipfile.ZipFile(io.BytesIO(export_xlsx(wb))) as z:
        text = "".join(z.read(n).decode("utf-8", "ignore")
                       for n in z.namelist() if n.endswith(".xml"))
    assert "SUM(A:A)" in text
    with zipfile.ZipFile(io.BytesIO(export_ods(wb)[0])) as z:
        text = z.read("content.xml").decode("utf-8", "ignore")
    assert "SUM([.A:.A])" in text


def test_whole_structural_shifts():
    from backend.spreadsheet import (delete_col, delete_row,
                                     fill_range, insert_col,
                                     insert_row)
    wb = _wb(dict(_BASE, D5={"v": "=SUM(A:B)+SUM(1:2)"}))

    def formulas(book):
        return sorted(c["v"] for c in
                      book["sheets"][0]["cells"].values()
                      if "SUM" in str(c["v"]))
    assert formulas(insert_col(wb, 0, 1)) == ["=SUM(B:C)+SUM(1:2)"]
    assert formulas(delete_col(wb, 0, 1)) == ["=SUM(A:A)+SUM(1:2)"]
    assert formulas(insert_row(wb, 0, 1)) == ["=SUM(A:B)+SUM(2:3)"]
    assert formulas(delete_row(wb, 0, 1)) == ["=SUM(A:B)+SUM(1:1)"]
    filled = fill_range(wb, 0, "D5", "E6")
    assert filled["sheets"][0]["cells"]["E6"]["v"] == \
        "=SUM(B:C)+SUM(2:3)"
    only = _wb({"D5": {"v": "=SUM(A:A)"}})
    assert delete_col(only, 0, 1)["sheets"][0]["cells"][
        "C5"]["v"] == "=SUM(#REF!)"


def test_js_grid_matches_whole_refs():
    script = """
import { evaluateWorkbook, parseWorkbook, insertCol, deleteCol,
  fillRange } from './mainfiles/frontend/js/features/create/spreadsheet_core.js';
const cells={A1:{v:'1'},A2:{v:'2'},B1:{v:'10'},B2:{v:'20'},
D5:{v:'=SUM(A:A)'},D6:{v:'=SUM(1:1)'},D7:{v:'=SUM($A:$B)'},
D8:{v:'=SUM(INDIRECT("A:A"))'},D9:{v:'=SUM(XFD:XFD)'},
D10:{v:'=VLOOKUP(2,A:B,2,FALSE)'}};
const wb=parseWorkbook(JSON.stringify(
  {sangam_sheet:1,sheets:[{name:'Sheet1',cells}]}));
console.log(JSON.stringify(evaluateWorkbook(wb)[0]));
console.log(insertCol(wb,0,1).sheets[0].cells.E5.v,
  deleteCol(wb,0,1).sheets[0].cells.C5.v,
  fillRange(wb,0,'D5','E5').sheets[0].cells.E5.v);
"""
    out = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        cwd=_ROOT, capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    vals = json.loads(out.stdout.strip().splitlines()[0])
    assert vals["D5"] == 3 and vals["D6"] == 11
    assert vals["D7"] == 33 and vals["D8"] == 3
    assert vals["D9"] == "#REF!" and vals["D10"] == 20
    assert out.stdout.strip().splitlines()[1] == \
        "=SUM(B:B) =SUM(#REF!) =SUM(B:B)"


def test_docs_current_to_batch92():
    def read(rel):
        return (_ROOT / rel).read_text(encoding="utf-8")
    for rel in ("README.md", "docs/README.md",
                "docs/planning/HANDOVER.md", "ARCHITECTURE.md"):
        text = read(rel)
        assert "2375ee9b1" in text, rel
        assert "b1324c4f4" in text, rel  # batch-91 seam, history
        assert "729" in text and "4 Partial" in text, rel
    assert "batches 1–92 merged" in read("README.md")
    assert "1,457 test" in read("README.md")
    index = read("docs/README.md")
    assert "954 tracked" in index and "949 tracked" in index
    assert "planning 843 → 847" in index  # b94-F table row
    links = read("docs/planning/ALL_GIVEN_LINKS.md")
    nums = [int(n) for n in re.findall(r"^\|\s*(\d+)\s*\|",
                                       links, re.M)]
    assert nums == list(range(1, 123))
    assert "count stays 122" in links and "2375ee9b1" in links
