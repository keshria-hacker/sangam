"""P51B94-F features/documents + docs/structure + tabs/journeys.

Intersection (SUM(A1:B2 B1:B2)) and union (SUM((A1,B2))) were
#VALUE! in both sheet engines, and XLSX export fused the
intersection refs (A1:B2B1:B2). LibreOffice-verified via XLSX:
intersection 30, disjoint #NULL!, A:A intersect 1:1 = 1,
union 21; ODS spells intersection ! and union ~. Both now
calculate in backend + JS, shift on insert/delete/fill, and
round-trip XLSX/ODS spellings. Docs re-based to batches
1-93 / bf549b207 / 958 MD. Tabs/journeys live results are
in P51B94-F.md.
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
        "sheets": [{"name": "Sheet1", "cells": cells},
                   {"name": "Sheet2",
                    "cells": {"A1": {"v": 100}}}]})


def _val(formula):
    from backend.spreadsheet import evaluate_workbook
    cells = dict(_BASE, D5={"v": formula})
    return evaluate_workbook(_wb(cells))[0]["D5"]


def test_intersection_calculates():
    assert _val("=SUM(A1:B2 B1:B2)") == 30  # was #VALUE!
    assert _val("=SUM(A1:A2 B1:B2)") == "#NULL!"  # disjoint
    assert _val("=SUM(A:A 1:1)") == 1  # whole col x row
    assert _val("=SUM(A1:B2 (B1:B2))") == 30
    assert _val("=SUM(Sheet1!A1:B2 Sheet1!B1:B2)") == 30
    assert _val("=SUM(A1:B2 Sheet2!A1:B2)") == "#NULL!"
    assert _val("=ROWS(A1:B2 B1:B2)") == 2
    assert _val("=SUM(OFFSET(A1,0,0,2,2) B1:B2)") == 30
    # Insignificant spaces stay insignificant.
    assert _val("=SUM( A1 : B2 )") == 33
    assert _val("=SUM (A1)") == 1
    assert _val("=A1 + B1") == 11
    assert _val("=SUM(A1, B1)") == 11


def test_union_calculates():
    assert _val("=SUM((A1,B2))") == 21  # was #VALUE!
    assert _val("=SUM((A1:A2,B1))") == 13
    assert _val("=COUNT((A1,B2))") == 2
    assert _val("=AVERAGE((A1,B2))") == 10.5
    assert _val("=SUM((A1:B2 B1:B2,A1))") == 31
    assert _val("=SUM(A1,B2)") == 21  # plain args unchanged


def test_intersection_union_export_spellings():
    from backend.document import odf_formula_to_excel
    from backend.spreadsheet import excel_formula_to_odf, export_ods, export_xlsx
    assert excel_formula_to_odf("=SUM(A1:B2 B1:B2)") == \
        "of:=SUM([.A1:.B2]![.B1:.B2])"
    assert excel_formula_to_odf("=SUM((A1,B2))") == \
        "of:=SUM(([.A1]~[.B2]))"
    assert excel_formula_to_odf("=SUM(A1,B2)") == \
        "of:=SUM([.A1];[.B2])"  # arg comma stays ;
    assert odf_formula_to_excel(
        "of:=SUM([.A1:.B2]![.B1:.B2])") == "=SUM(A1:B2 B1:B2)"
    assert odf_formula_to_excel(
        "of:=SUM(([.A1]~[.B2]))") == "=SUM((A1,B2))"
    wb = _wb(dict(_BASE, D5={"v": "=SUM(A1:B2 B1:B2)"},
                  D6={"v": "=SUM((A1,B2))"}))
    with zipfile.ZipFile(io.BytesIO(export_xlsx(wb))) as z:
        text = "".join(z.read(n).decode("utf-8", "ignore")
                       for n in z.namelist()
                       if n.endswith(".xml"))
    assert "SUM(A1:B2 B1:B2)" in text  # was fused A1:B2B1:B2
    assert "SUM((A1,B2))" in text
    with zipfile.ZipFile(io.BytesIO(export_ods(wb)[0])) as z:
        text = z.read("content.xml").decode("utf-8", "ignore")
    assert "SUM([.A1:.B2]![.B1:.B2])" in text
    assert "SUM(([.A1]~[.B2]))" in text


def test_intersection_union_structural_shifts():
    from backend.spreadsheet import delete_col, fill_range, insert_col, insert_row
    wb = _wb(dict(_BASE, D5={
        "v": "=SUM(A1:B2 B1:B2)+SUM((A1,B2))"}))

    def formulas(book):
        return sorted(c["v"] for c in
                      book["sheets"][0]["cells"].values()
                      if "SUM" in str(c["v"]))
    assert formulas(insert_col(wb, 0, 1)) == \
        ["=SUM(B1:C2 C1:C2)+SUM((B1,C2))"]
    assert formulas(insert_row(wb, 0, 1)) == \
        ["=SUM(A2:B3 B2:B3)+SUM((A2,B3))"]
    filled = fill_range(wb, 0, "D5", "E6")
    assert filled["sheets"][0]["cells"]["E6"]["v"] == \
        "=SUM(B2:C3 C2:C3)+SUM((B2,C3))"
    assert delete_col(wb, 0, 1)["sheets"][0]["cells"][
        "C5"]["v"].startswith("=SUM(#REF!")


def test_js_grid_matches_intersection_union():
    script = """
import { evaluateWorkbook, parseWorkbook }
  from './mainfiles/frontend/js/features/create/spreadsheet_core.js';
const cells={A1:{v:'1'},A2:{v:'2'},B1:{v:'10'},B2:{v:'20'},
D5:{v:'=SUM(A1:B2 B1:B2)'},D6:{v:'=SUM(A1:A2 B1:B2)'},
D7:{v:'=SUM((A1,B2))'},D8:{v:'=SUM(A:A 1:1)'},
D9:{v:'=SUM (A1)'},D10:{v:'=SUM( A1 : B2 )'}};
const wb=parseWorkbook(JSON.stringify(
  {sangam_sheet:1,sheets:[{name:'Sheet1',cells}]}));
console.log(JSON.stringify(evaluateWorkbook(wb)[0]));
"""
    out = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        cwd=_ROOT, capture_output=True, text=True, timeout=30, check=False)
    assert out.returncode == 0, out.stderr
    vals = json.loads(out.stdout.strip().splitlines()[0])
    assert vals["D5"] == 30 and vals["D6"] == "#NULL!"
    assert vals["D7"] == 21 and vals["D8"] == 1
    assert vals["D9"] == 1 and vals["D10"] == 33


def test_docs_current_to_batch93():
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
