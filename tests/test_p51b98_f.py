"""P51B98-F features/documents + docs/structure + tabs/journeys.

Multi-area INDEX was broken: INDEX((A1:B2,D1:E2),1,1,2)
read #VALUE! (only 2-3 arguments were accepted), the
no-area form flattened both areas and read #REF!, AREAS
of a union read #VALUE!, and SUM(INDEX(A1:B2,0,0)) read
#VALUE!. LibreOffice-verified (XLSX and ODS in, both
recalculated): area picks 10/4/40, whole column/row/area
sums 40/30/100, omitted row/column/area sums 60/70/100,
area 3 #REF!, area 0/-1 and negative row/column Err:502,
area 1.9 truncates, AREAS((A1:B2,D1:E2)) = 2, ROW/
COLUMN/CELL of a picked area point at its cells ($D$2).
Backend + JS mirror + XLSX/ODS round-trip now agree.
Docs re-based to batches 1-97 / 756aa264e / 975 MD.
Tabs/journeys live results are in P51B98-F.md.
"""
import json
import os
import re
import subprocess
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _wb():
    from backend.spreadsheet import normalize_workbook
    return normalize_workbook({"sangam_sheet": 1, "active": 0,
        "names": [{"name": "Prices",
                   "ref": "(Sheet1!A1:B2,Sheet1!D1:E2)"}],
        "sheets": [{"name": "Sheet1", "cells": {
            "A1": {"v": 1}, "B1": {"v": 2},
            "A2": {"v": 3}, "B2": {"v": 4},
            "D1": {"v": 10}, "E1": {"v": 20},
            "D2": {"v": 30}, "E2": {"v": 40},
            "G1": {"v": "=INDEX((A1:B2,D1:E2),1,1,2)"},
            "G2": {"v": "=INDEX((A1:B2,D1:E2),2,2)"},
            "G3": {"v": "=SUM(INDEX((A1:B2,D1:E2),0,1,2))"},
            "G4": {"v": "=SUM(INDEX((A1:B2,D1:E2),1,0,2))"},
            "G5": {"v": "=SUM(INDEX((A1:B2,D1:E2),,,2))"},
            "G6": {"v": "=INDEX((A1:B2,D1:E2),1,1,3)"},
            "G7": {"v": "=INDEX((A1:B2,D1:E2),1,1,0)"},
            "G8": {"v": "=INDEX(A1:B2,-1,1)"},
            "G9": {"v": "=AREAS((A1:B2,D1:E2))"},
            "G10": {"v": "=SUM(INDEX(A1:B2,0,0))"},
            "G11": {"v": "=INDEX(Prices,1,1,2)"},
            "G12": {"v": "=AREAS(Prices)"},
            "G13": {"v": "=ROW(INDEX((A1:B2,D1:E2),2,1,2))"},
            "G14": {"v": '=CELL("address",'
                         'INDEX((A1:B2,D1:E2),2,1,2))'},
            "G15": {"v": "=INDEX((A1:B2,D1:E2),2)"},
            "G16": {"v": "=INDEX((A1:B2,D1:E2),1,1,1.9)"}}}]})


_EXPECTED = {"A1": 1, "B1": 2, "A2": 3, "B2": 4,
             "D1": 10, "E1": 20, "D2": 30, "E2": 40,
             "G1": 10, "G2": 4, "G3": 40, "G4": 30,
             "G5": 100, "G6": "#REF!", "G7": "#VALUE!",
             "G8": "#VALUE!", "G9": 2, "G10": 10,
             "G11": 10, "G12": 2, "G13": 2, "G14": "$D$2",
             "G15": "#VALUE!", "G16": 1}


def test_multi_area_index_and_areas_calculate():
    from backend.spreadsheet import evaluate_workbook
    assert evaluate_workbook(_wb())[0] == _EXPECTED


def test_multi_area_ods_spellings_both_ways():
    from backend.document import odf_formula_to_excel
    from backend.spreadsheet import excel_formula_to_odf
    # LibreOffice's own ODS spellings (verified by
    # conversion: it writes the parenthesised union).
    assert excel_formula_to_odf(
        "=INDEX((A1:B2,D1:E2),1,1,2)") == \
        "of:=INDEX(([.A1:.B2]~[.D1:.E2]);1;1;2)"
    assert odf_formula_to_excel(
        "of:=INDEX(([.A1:.B2]~[.D1:.E2]);1;1;2)") == \
        "=INDEX((A1:B2,D1:E2),1,1,2)"
    assert odf_formula_to_excel(
        "of:=AREAS(([.A1:.B2]~[.D1:.E2]))") == \
        "=AREAS((A1:B2,D1:E2))"


def test_multi_area_ods_xlsx_round_trip():
    from backend.spreadsheet import evaluate_workbook, export_ods, export_xlsx, import_sheet_file
    ods = import_sheet_file("s.ods", export_ods(_wb())[0])
    assert evaluate_workbook(ods)[0] == _EXPECTED
    xlsx = import_sheet_file("s.xlsx", export_xlsx(_wb()))
    assert evaluate_workbook(xlsx)[0] == _EXPECTED
    assert xlsx["sheets"][0]["cells"]["G1"]["v"] == \
        "=INDEX((A1:B2,D1:E2),1,1,2)"


def test_js_grid_matches_multi_area():
    script = """
import { evaluateWorkbook, parseWorkbook }
  from './mainfiles/frontend/js/features/create/spreadsheet_core.js';
const cells={A1:{v:'1'},B1:{v:'2'},A2:{v:'3'},B2:{v:'4'},
D1:{v:'10'},E1:{v:'20'},D2:{v:'30'},E2:{v:'40'}};
const forms=['=INDEX((A1:B2,D1:E2),1,1,2)',
'=INDEX((A1:B2,D1:E2),2,2)',
'=SUM(INDEX((A1:B2,D1:E2),0,1,2))',
'=SUM(INDEX((A1:B2,D1:E2),1,0,2))',
'=SUM(INDEX((A1:B2,D1:E2),,,2))',
'=INDEX((A1:B2,D1:E2),1,1,3)','=INDEX((A1:B2,D1:E2),1,1,0)',
'=INDEX(A1:B2,-1,1)','=AREAS((A1:B2,D1:E2))',
'=SUM(INDEX(A1:B2,0,0))','=INDEX(Prices,1,1,2)',
'=AREAS(Prices)','=ROW(INDEX((A1:B2,D1:E2),2,1,2))',
'=CELL("address",INDEX((A1:B2,D1:E2),2,1,2))',
'=INDEX((A1:B2,D1:E2),2)','=INDEX((A1:B2,D1:E2),1,1,1.9)'];
forms.forEach((f,i)=>cells['G'+(i+1)]={v:f});
const wb=parseWorkbook(JSON.stringify({sangam_sheet:1,
names:[{name:'Prices',ref:'(Sheet1!A1:B2,Sheet1!D1:E2)'}],
sheets:[{name:'Sheet1',cells}]}));
console.log(JSON.stringify(evaluateWorkbook(wb)[0]));
"""
    out = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        cwd=_ROOT, capture_output=True, text=True, timeout=30, check=False)
    assert out.returncode == 0, out.stderr
    vals = json.loads(out.stdout.strip().splitlines()[0])
    assert vals == _EXPECTED


def test_docs_current_to_batch97():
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
