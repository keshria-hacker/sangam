"""P50-OFFICE: GROUPBY/PIVOTBY/PERCENTOF/TRIMRANGE.

The modern aggregation family recorded as a leftover
since P46 (grouped there with the service-bound names,
but these four are pure local calculation). Eta-reduced
aggregators (SUM, PERCENTOF, ...) and LAMBDA aggregators
work, including in BYROW/BYCOL/MAP. LibreOffice 24.2.7.2
reads all four #NAME? in every spelling (verified) and
preserves the _xlfn. spelling through XLSX<->ODS
conversion, eta _xlfn.SUM included; semantics follow
Microsoft's documented behaviour. CELL/INFO stay
#NAME? (P48 record). Four functions in both engines
(KNOWN_FUNCTIONS 488 -> 492).
"""
from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import zipfile
from pathlib import Path

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _book(formula, names=None):
    cells = {
        "A1": {"v": "Region"}, "B1": {"v": "Quarter"},
        "C1": {"v": "Sales"},
        "A2": {"v": "North"}, "B2": {"v": "Q1"},
        "C2": {"v": "10"},
        "A3": {"v": "South"}, "B3": {"v": "Q1"},
        "C3": {"v": "20"},
        "A4": {"v": "North"}, "B4": {"v": "Q2"},
        "C4": {"v": "30"},
        "A5": {"v": "South"}, "B5": {"v": "Q2"},
        "C5": {"v": "40"},
        "A6": {"v": "North"}, "B6": {"v": "Q1"},
        "C6": {"v": "50"},
        "K1": {"v": formula},
    }
    wb = {"sangam_sheet": 1, "sheets": [
        {"name": "Data", "cells": cells}]}
    if names:
        wb["names"] = names
    return wb


def _grid(formula, rows=8, cols=4, **kwargs):
    """The spill starting at K1 as rows of values."""
    from backend.spreadsheet import evaluate_workbook
    values = evaluate_workbook(_book(formula, **kwargs))[0]
    return [[values.get(f"{chr(75 + c)}{r + 1}")
             for c in range(cols)] for r in range(rows)]


def _value(formula, **kwargs):
    return _grid(formula, rows=1, cols=1, **kwargs)[0][0]


# ------------------------------------------------------------- PERCENTOF
def test_percentof_share_of_total():
    assert _value("=PERCENTOF(C2:C3,C2:C6)") == 0.2
    assert _value("=PERCENTOF(30,150)") == 0.2
    assert _value("=PERCENTOF(C2:C6,C2:C6)") == 1
    assert _value("=PERCENTOF(5,0)") == "#DIV/0!"
    assert _value("=PERCENTOF(5)") == "#VALUE!"
    assert _value("=PERCENTOF(5,10,15)") == "#VALUE!"


# ------------------------------------------------------------- TRIMRANGE
def test_trimrange_trims_outer_blanks():
    grid = _grid("=TRIMRANGE(A1:C8)", rows=7, cols=3)
    assert grid[0] == ["Region", "Quarter", "Sales"]
    assert grid[5] == ["North", "Q1", 50]
    assert grid[6] == [None, None, None]
    assert _value("=ROWS(TRIMRANGE(A1:C8))") == 6
    assert _value("=ROWS(TRIMRANGE(A1:C8,0,0))") == 8
    assert _value("=ROWS(TRIMRANGE(A6:C8,1,0))") == 3
    assert _value("=ROWS(TRIMRANGE(A1:C8,2,0))") == 6
    assert _value("=COLUMNS(TRIMRANGE(A1:E6,0,3))") == 3
    assert _value("=SUM(TRIMRANGE(C1:C8))") == 150
    # Interior blanks stay.
    assert _value("=ROWS(TRIMRANGE(C2:C6))") == 5
    for formula in ("=TRIMRANGE(F1:H3)",
                    "=TRIMRANGE(A1:C6,4)",
                    "=TRIMRANGE(A1:C6,0,-1)",
                    "=TRIMRANGE()",
                    "=TRIMRANGE(A1:C6,0,0,0)"):
        assert _value(formula) in ("#CALC!", "#VALUE!"), formula
    assert _value("=TRIMRANGE(F1:H3)") == "#CALC!"
    assert _value("=TRIMRANGE(A1:C6,4)") == "#VALUE!"


# ------------------------------------------------------------- GROUPBY
def test_groupby_eta_sum_and_total():
    grid = _grid("=GROUPBY(A2:A6,C2:C6,SUM,0,0)", rows=3, cols=2)
    assert grid == [["North", 90], ["South", 60],
                    [None, None]]
    grid = _grid("=GROUPBY(A2:A6,C2:C6,SUM)", rows=4, cols=2)
    assert grid[:3] == [["North", 90], ["South", 60],
                        ["Total", 150]]
    grid = _grid("=GROUPBY(A2:A6,C2:C6,SUM,0,-1)",
                 rows=4, cols=2)
    assert grid[:3] == [["Total", 150], ["North", 90],
                        ["South", 60]]


def test_groupby_percentof_lambda_and_stack():
    grid = _grid("=GROUPBY(A2:A6,C2:C6,PERCENTOF,0,0)",
                 rows=2, cols=2)
    assert grid == [["North", 0.6], ["South", 0.4]]
    grid = _grid(
        "=GROUPBY(A2:A6,C2:C6,"
        "LAMBDA(v,MAX(v)-MIN(v)),0,0)", rows=2, cols=2)
    assert grid == [["North", 40], ["South", 20]]
    grid = _grid(
        "=GROUPBY(A2:A6,C2:C6,HSTACK(SUM,AVERAGE),0,0)",
        rows=2, cols=3)
    assert grid == [["North", 90, 30], ["South", 60, 30]]
    # Two-argument lambda reads subset and totalset.
    grid = _grid(
        "=GROUPBY(A2:A6,C2:C6,"
        "LAMBDA(s,t,SUM(s)/SUM(t)),0,0)", rows=2, cols=2)
    assert grid == [["North", 0.6], ["South", 0.4]]
    # Values columns line up with functions positionally.
    grid = _grid(
        "=GROUPBY(A2:A6,HSTACK(C2:C6,C2:C6),"
        "HSTACK(SUM,AVERAGE),0,0)", rows=2, cols=3)
    assert grid == [["North", 90, 30], ["South", 60, 30]]


def test_groupby_headers_sort_filter():
    grid = _grid("=GROUPBY(A1:A6,C1:C6,SUM,3,0)",
                 rows=3, cols=2)
    assert grid == [["Region", "Sales"], ["North", 90],
                    ["South", 60]]
    # Automatic: header row detected, not shown (one level).
    grid = _grid("=GROUPBY(A1:A6,C1:C6,SUM,,0)",
                 rows=2, cols=2)
    assert grid == [["North", 90], ["South", 60]]
    grid = _grid("=GROUPBY(A2:A6,C2:C6,SUM,2,0)",
                 rows=3, cols=2)
    assert grid == [["Row Field 1", "Value 1"],
                    ["North", 90], ["South", 60]]
    # Sort by the aggregated values, ascending.
    grid = _grid("=GROUPBY(A2:A6,C2:C6,SUM,0,1,2)",
                 rows=3, cols=2)
    assert grid == [["South", 60], ["North", 90],
                    ["Total", 150]]
    grid = _grid("=GROUPBY(A2:A6,C2:C6,SUM,0,0,-1)",
                 rows=2, cols=2)
    assert grid == [["South", 60], ["North", 90]]
    grid = _grid(
        "=GROUPBY(A2:A6,C2:C6,SUM,0,,,C2:C6>=30)",
        rows=3, cols=2)
    assert grid == [["North", 80], ["South", 40],
                    ["Total", 120]]


def test_groupby_two_fields_subtotals():
    grid = _grid("=GROUPBY(A2:B6,C2:C6,SUM,0,2)",
                 rows=7, cols=3)
    assert grid == [
        ["North", "Q1", 60], ["North", "Q2", 30],
        ["North", None, 90],
        ["South", "Q1", 20], ["South", "Q2", 40],
        ["South", None, 60],
        ["Grand Total", None, 150]]


def test_groupby_errors():
    for formula, want in (
            ("=GROUPBY(A2:A6,C2:C5,SUM)", "#VALUE!"),
            ("=GROUPBY(A2:A6,C2:C6,FOO)", "#NAME?"),
            ("=GROUPBY(A2:A6,C2:C6,5)", "#VALUE!"),
            ("=GROUPBY(A2:A6,C2:C6)", "#VALUE!"),
            ("=GROUPBY(A2:A6,C2:C6,SUM,9)", "#VALUE!"),
            ("=GROUPBY(A2:A6,C2:C6,SUM,0,0,9)", "#VALUE!"),
            ("=GROUPBY(A2:A6,C2:C6,SUM,0,0,,C2:C3)",
             "#VALUE!")):
        assert _value(formula) == want, formula


# ------------------------------------------------------------- PIVOTBY
def test_pivotby_matrix_and_totals():
    grid = _grid("=PIVOTBY(A2:A6,B2:B6,C2:C6,SUM,0,0,,0)",
                 rows=3, cols=3)
    assert grid == [[None, "Q1", "Q2"],
                    ["North", 60, 30], ["South", 20, 40]]
    grid = _grid("=PIVOTBY(A2:A6,B2:B6,C2:C6,SUM)",
                 rows=4, cols=4)
    assert grid == [[None, "Q1", "Q2", "Total"],
                    ["North", 60, 30, 90],
                    ["South", 20, 40, 60],
                    ["Total", 80, 70, 150]]


def test_pivotby_percentof_relative_to():
    grid = _grid(
        "=PIVOTBY(A2:A6,B2:B6,C2:C6,PERCENTOF,0,0,,0,,,0)",
        rows=3, cols=3)
    assert grid[1][1] == 0.75
    assert abs(grid[1][2] - 30 / 70) < 1e-12
    assert grid[2][1] == 0.25
    grid = _grid(
        "=PIVOTBY(A2:A6,B2:B6,C2:C6,PERCENTOF,0,0,,0,,,1)",
        rows=3, cols=3)
    assert abs(grid[1][1] - 60 / 90) < 1e-12
    assert abs(grid[2][2] - 40 / 60) < 1e-12
    grid = _grid(
        "=PIVOTBY(A2:A6,B2:B6,C2:C6,PERCENTOF,0,0,,0,,,2)",
        rows=3, cols=3)
    assert grid[1][1] == 0.4
    assert abs(grid[2][2] - 40 / 150) < 1e-12


def test_pivotby_errors():
    for formula, want in (
            ("=PIVOTBY(A2:A6,B2:B5,C2:C6,SUM)", "#VALUE!"),
            ("=PIVOTBY(A2:A6,B2:B6,C2:C6,FOO)", "#NAME?"),
            ("=PIVOTBY(A2:A6,B2:B6,C2:C6)", "#VALUE!"),
            ("=PIVOTBY(A2:A6,B2:B6,C2:C6,PERCENTOF,"
             "0,0,,0,,,,9)", "#VALUE!")):
        assert _value(formula) == want, formula


# ------------------------------------------------------------- eta helpers
def test_eta_in_lambda_helpers():
    grid = _grid("=BYROW(C2:C3,SUM)", rows=2, cols=1)
    assert grid == [[10], [20]]
    grid = _grid("=BYCOL(C2:C6,SUM)", rows=1, cols=1)
    assert grid == [[150]]
    grid = _grid("=MAP(C2:C3,ABS)", rows=2, cols=1)
    assert grid == [[10], [20]]
    assert _value("=BYROW(C2:C3,FOO)") == "#NAME?"
    assert _value("=BYROW(C2:C3,5)") == "#CALC!"


# ------------------------------------------------------------- file spelling
def _file_wb():
    cells = dict(_book("=GROUPBY(A2:A6,C2:C6,SUM,0,0)")
                 ["sheets"][0]["cells"])
    cells["K5"] = {"v": "=PIVOTBY(A2:A6,B2:B6,C2:C6,SUM,0,0,,0)"}
    cells["K9"] = {"v": "=PERCENTOF(C2:C3,C2:C6)"}
    cells["K10"] = {"v": "=TRIMRANGE(A1:C8)"}
    return {"sangam_sheet": 1,
            "sheets": [{"name": "Data", "cells": cells}]}


def test_xlsx_spelling_and_round_trip():
    from backend.spreadsheet import (
        evaluate_workbook,
        export_xlsx,
        import_xlsx,
    )
    data = export_xlsx(_file_wb())
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        text = "".join(
            archive.read(name).decode("utf-8", "ignore")
            for name in archive.namelist()
            if name.endswith(".xml"))
    # All four ride _xlfn. in XLSX, eta SUM included
    # (LibreOffice preserves the spelling, reads #NAME?
    # — verified).
    for name in ("GROUPBY", "PIVOTBY", "PERCENTOF",
                 "TRIMRANGE", "SUM"):
        assert f"_xlfn.{name}" in text, name
    values = evaluate_workbook(import_xlsx(data))[0]
    assert values["K1"] == "North"
    assert values["L1"] == 90
    assert values["K9"] == 0.2
    assert values["K10"] == "Region"


def test_ods_spelling_and_round_trip():
    from backend.spreadsheet import (
        evaluate_workbook,
        export_notes,
        export_ods,
        import_ods,
    )
    wb = _file_wb()
    data, _note = export_ods(wb)
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        content = archive.read("content.xml").decode()
    for name in ("GROUPBY", "PIVOTBY", "PERCENTOF",
                 "TRIMRANGE", "SUM"):
        assert f"_xlfn.{name}" in content, name
    notes = export_notes(wb, "ods")
    assert any("GROUPBY" in note for note in notes), notes
    values = evaluate_workbook(import_ods(data))[0]
    assert values["K1"] == "North"
    assert values["L1"] == 90
    assert values["K9"] == 0.2
    assert values["K10"] == "Region"


def test_defined_name_cannot_shadow_new_functions():
    from backend.spreadsheet import defined_name_from_spec
    for name in ("GROUPBY", "PIVOTBY", "PERCENTOF",
                 "TRIMRANGE"):
        result = defined_name_from_spec(
            {"name": name, "ref": "Data!$A$1"},
            [], ["Data"])
        assert "entry" not in result, name
        assert "formula word" in result["error"], name


def test_existing_defined_name_keeps_its_meaning():
    wb = _book("=Groupby(5)", names=[
        {"name": "Groupby", "ref": "LAMBDA(n,n+1000)"}])
    from backend.spreadsheet import evaluate_workbook
    assert evaluate_workbook(wb)[0]["K1"] == 1005


def test_known_functions_count():
    from backend.spreadsheet import KNOWN_FUNCTIONS
    assert len(KNOWN_FUNCTIONS) == 505  # +SINGLE P51B102-F  # P51B89-F CELL: 502 -> 503


# ------------------------------------------------------------- JS mirror
def test_js_mirror_p50_family():
    script = """
import * as C from './mainfiles/frontend/js/features/create/spreadsheet_core.js';
const formulas = JSON.parse(process.argv[1]);
const out = [];
for (const formula of formulas) {
  const cells = {
    A1:{v:'Region'},B1:{v:'Quarter'},C1:{v:'Sales'},
    A2:{v:'North'},B2:{v:'Q1'},C2:{v:'10'},
    A3:{v:'South'},B3:{v:'Q1'},C3:{v:'20'},
    A4:{v:'North'},B4:{v:'Q2'},C4:{v:'30'},
    A5:{v:'South'},B5:{v:'Q2'},C5:{v:'40'},
    A6:{v:'North'},B6:{v:'Q1'},C6:{v:'50'},
    K1:{v:formula}};
  const wb = {sangam_sheet:1,
    sheets:[{name:'Data',cells}]};
  const values = C.evaluateWorkbook(
    C.normalizeWorkbook(wb))[0];
  const grid = [];
  for (let r = 1; r <= 8; r += 1) {
    const row = [];
    for (const col of ['K','L','M','N']) {
      row.push(values[col + r] ?? null);
    }
    grid.push(row);
  }
  out.push(grid);
}
console.log(JSON.stringify(out));
"""
    formulas = [
        "=PERCENTOF(C2:C3,C2:C6)",
        "=GROUPBY(A2:A6,C2:C6,SUM)",
        "=GROUPBY(A2:A6,C2:C6,PERCENTOF,0,0)",
        "=GROUPBY(A2:B6,C2:C6,SUM,0,2)",
        "=GROUPBY(A1:A6,C1:C6,SUM,3,0)",
        "=GROUPBY(A2:A6,C2:C6,HSTACK(SUM,AVERAGE),0,0)",
        "=PIVOTBY(A2:A6,B2:B6,C2:C6,SUM)",
        "=PIVOTBY(A2:A6,B2:B6,C2:C6,PERCENTOF,0,0,,0,,,1)",
        "=TRIMRANGE(A1:C8)",
        "=BYROW(C2:C3,SUM)",
        "=GROUPBY(A2:A6,C2:C6,FOO)",
        "=TRIMRANGE(F1:H3)",
    ]
    result = subprocess.run(
        ["node", "--input-type=module", "-e", script,
         json.dumps(formulas)],
        check=False, cwd=_ROOT, capture_output=True,
        text=True, timeout=60)
    assert result.returncode == 0, result.stderr
    grids = json.loads(result.stdout)
    for formula, grid in zip(formulas, grids, strict=True):
        want = _grid(formula, rows=8, cols=4)
        for r in range(8):
            for c in range(4):
                got, exp = grid[r][c], want[r][c]
                if isinstance(exp, float):
                    assert abs(got - exp) < 1e-12, \
                        (formula, r, c, got, exp)
                else:
                    assert got == exp, \
                        (formula, r, c, got, exp)
