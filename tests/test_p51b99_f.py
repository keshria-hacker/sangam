"""P51B99-F features/documents + docs/structure + tabs/journeys.

ROWS/COLUMNS/ISREF reference-shape family was wrong:
ROWS((A1:B2,D1:E2)) read the flattened union as 8 rows
x 1 column, ROWS(5)/ROWS("x")/ROWS(A1+1) and a scalar
defined name read 1, ISREF of a union (also through a
defined name) read FALSE, and a lazy branch picking a
reference (IF/IFS/SWITCH/CHOOSE) read #VALUE!/FALSE in
ROWS/ROW/CELL/ISREF. LibreOffice-verified (XLSX and ODS
in, both recalculated, cached values stripped for ODS):
union and scalar shapes are Err:504, ISREF(union) TRUE,
ISREF(IF(TRUE,A1,B1))/ISREF(CHOOSE(1,A1)) TRUE,
ROW(CHOOSE(2,A1,B2)) 2, CELL("address",IF(TRUE,B2,A1))
$B$2, ROWS(IF(FALSE,A1:B2)) Err:504. Backend + JS mirror
+ XLSX/ODS round-trip now agree; array values keep their
shape. Docs re-based to batches 1-98 / bec27168b /
981 MD. Tabs/journeys live results are in P51B99-F.md.
"""
import json
import os
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _wb():
    from backend.spreadsheet import normalize_workbook
    return normalize_workbook({"sangam_sheet": 1, "active": 0,
        "names": [{"name": "Prices",
                   "ref": "(Sheet1!A1:B2,Sheet1!D1:E2)"},
                  {"name": "TaxRate", "ref": "0.1"}],
        "sheets": [{"name": "Sheet1", "cells": {
            "A1": {"v": 1}, "B1": {"v": 2},
            "A2": {"v": 3}, "B2": {"v": 4},
            "D1": {"v": 10}, "E1": {"v": 20},
            "D2": {"v": 30}, "E2": {"v": 40},
            "G1": {"v": "=ROWS((A1:B2,D1:E2))"},
            "G2": {"v": "=COLUMNS((A1:B2,D1:E2))"},
            "G3": {"v": "=ROWS(Prices)"},
            "G4": {"v": "=ROWS(5)"},
            "G5": {"v": '=COLUMNS("x")'},
            "G6": {"v": "=ROWS(A1+1)"},
            "G7": {"v": "=ROWS(TaxRate)"},
            "G8": {"v": "=ISREF((A1:B2,D1:E2))"},
            "G9": {"v": "=ISREF(Prices)"},
            "G10": {"v": "=ISREF((A1:B2,5))"},
            "G11": {"v": "=ROWS(IF(TRUE,A1:B2,D1:E2))"},
            "G12": {"v": "=COLUMNS(IF(FALSE,A1:B2,D1:E2))"},
            "G13": {"v": "=ISREF(IF(TRUE,A1,B1))"},
            "G14": {"v": "=ISREF(CHOOSE(1,A1,B1))"},
            "G15": {"v": "=ROW(CHOOSE(2,A1,B2))"},
            "G16": {"v": '=CELL("address",IF(TRUE,B2,A1))'},
            "G17": {"v": "=ROWS(IF(FALSE,A1:B2))"},
            "G18": {"v": "=ROWS({1,2;3,4})"},
            "G19": {"v": "=ROWS(SEQUENCE(3))"},
            "G20": {"v": "=ROWS(A1:B2)"},
            "G21": {"v": "=ISREF(IFS(TRUE,A1))"},
            "G22": {"v": "=ISREF(SWITCH(1,1,A1))"},
            "G23": {"v": "=ROWS(NA())"},
            "G24": {"v": "=ISREF(5)"}}}]})


_EXPECTED = {"A1": 1, "B1": 2, "A2": 3, "B2": 4,
             "D1": 10, "E1": 20, "D2": 30, "E2": 40,
             "G1": "#VALUE!", "G2": "#VALUE!",
             "G3": "#VALUE!", "G4": "#VALUE!",
             "G5": "#VALUE!", "G6": "#VALUE!",
             "G7": "#VALUE!", "G8": True, "G9": True,
             "G10": False, "G11": 2, "G12": 2, "G13": True,
             "G14": True, "G15": 2, "G16": "$B$2",
             "G17": "#VALUE!", "G18": 2, "G19": 3,
             "G20": 2, "G21": True, "G22": True,
             "G23": "#N/A", "G24": False}


def test_rows_columns_isref_shapes_calculate():
    from backend.spreadsheet import evaluate_workbook
    assert evaluate_workbook(_wb())[0] == _EXPECTED


def test_rows_columns_ods_spellings_both_ways():
    from backend.document import odf_formula_to_excel
    from backend.spreadsheet import excel_formula_to_odf
    # LibreOffice's own ODS spellings (verified by
    # conversion: it writes the parenthesised union).
    assert excel_formula_to_odf("=ROWS((A1:B2,D1:E2))") == \
        "of:=ROWS(([.A1:.B2]~[.D1:.E2]))"
    assert odf_formula_to_excel(
        "of:=ROWS(([.A1:.B2]~[.D1:.E2]))") == \
        "=ROWS((A1:B2,D1:E2))"
    assert odf_formula_to_excel(
        "of:=ISREF(([.A1:.B2]~[.D1:.E2]))") == \
        "=ISREF((A1:B2,D1:E2))"


def test_rows_columns_ods_xlsx_round_trip():
    from backend.spreadsheet import (evaluate_workbook,
                                     export_ods, export_xlsx,
                                     import_sheet_file)
    ods = import_sheet_file("s.ods", export_ods(_wb())[0])
    assert evaluate_workbook(ods)[0] == _EXPECTED
    xlsx = import_sheet_file("s.xlsx", export_xlsx(_wb()))
    assert evaluate_workbook(xlsx)[0] == _EXPECTED
    assert xlsx["sheets"][0]["cells"]["G1"]["v"] == \
        "=ROWS((A1:B2,D1:E2))"


def test_js_grid_matches_rows_columns_isref():
    script = """
import { evaluateWorkbook, parseWorkbook }
  from './mainfiles/frontend/js/features/create/spreadsheet_core.js';
const cells={A1:{v:'1'},B1:{v:'2'},A2:{v:'3'},B2:{v:'4'},
D1:{v:'10'},E1:{v:'20'},D2:{v:'30'},E2:{v:'40'}};
const forms=['=ROWS((A1:B2,D1:E2))','=COLUMNS((A1:B2,D1:E2))',
'=ROWS(Prices)','=ROWS(5)','=COLUMNS("x")','=ROWS(A1+1)',
'=ROWS(TaxRate)','=ISREF((A1:B2,D1:E2))','=ISREF(Prices)',
'=ISREF((A1:B2,5))','=ROWS(IF(TRUE,A1:B2,D1:E2))',
'=COLUMNS(IF(FALSE,A1:B2,D1:E2))','=ISREF(IF(TRUE,A1,B1))',
'=ISREF(CHOOSE(1,A1,B1))','=ROW(CHOOSE(2,A1,B2))',
'=CELL("address",IF(TRUE,B2,A1))','=ROWS(IF(FALSE,A1:B2))',
'=ROWS({1,2;3,4})','=ROWS(SEQUENCE(3))','=ROWS(A1:B2)',
'=ISREF(IFS(TRUE,A1))','=ISREF(SWITCH(1,1,A1))',
'=ROWS(NA())','=ISREF(5)'];
forms.forEach((f,i)=>cells['G'+(i+1)]={v:f});
const wb=parseWorkbook(JSON.stringify({sangam_sheet:1,
names:[{name:'Prices',ref:'(Sheet1!A1:B2,Sheet1!D1:E2)'},
{name:'TaxRate',ref:'0.1'}],
sheets:[{name:'Sheet1',cells}]}));
console.log(JSON.stringify(evaluateWorkbook(wb)[0]));
"""
    out = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        cwd=_ROOT, capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    vals = json.loads(out.stdout.strip().splitlines()[0])
    assert vals == _EXPECTED


def test_docs_current_to_batch98():
    def read(rel):
        return (_ROOT / rel).read_text(encoding="utf-8")
    for rel in ("README.md", "docs/README.md",
                "docs/planning/HANDOVER.md", "ARCHITECTURE.md"):
        text = read(rel)
        assert "bec27168b" in text, rel
        assert "756aa264e" in text, rel  # batch-97 seam
        assert "643df4018" in text, rel  # batch-96 seam
        assert "729" in text and "4 Partial" in text, rel
    assert "batches 1–98 merged" in read("README.md")
    assert "1,478 test" in read("README.md")
    assert "3,786 commits" in read("ARCHITECTURE.md")
    index = read("docs/README.md")
    assert "981 tracked" in index and "975 tracked" in index
    assert "planning 870 → 875" in index  # b100-F history
    links = read("docs/planning/ALL_GIVEN_LINKS.md")
    nums = [int(n) for n in re.findall(r"^\|\s*(\d+)\s*\|",
                                       links, re.M)]
    assert nums == list(range(1, 123))
    assert "count stays 122" in links and "bec27168b" in links
    rows = json.loads(read(
        "docs/planning/FEATURE_TRACEABILITY.json"))
    assert Counter(r["observed_status"] for r in rows) == {
        "Implemented": 729, "Partially implemented": 4}
