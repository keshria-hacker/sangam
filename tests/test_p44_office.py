"""P44-OFFICE: the database and matrix families
recorded in P43.

DAVERAGE/DCOUNT/DCOUNTA/DGET/DMAX/DMIN/DPRODUCT/
DSTDEV/DSTDEVP/DSUM/DVAR/DVARP and MMULT/MINVERSE/
MDETERM/MUNIT all read #NAME? before. Sixteen
functions in both engines (KNOWN_FUNCTIONS
397 -> 413), criteria matching reusing the
COUNTIF-style matcher, computed criteria evaluated
per record with relative rows shifting from the
first data row, and matrix results spilling like
the other array families.

Expected values verified against LibreOffice
24.2.7.2 conversions both directions. Where Excel
and LibreOffice differ, Excel wins: a bad field or
criteria label is #VALUE! (LibreOffice Err:504),
DGET with several matches is #NUM! (Err:502),
spread of too few values is #DIV/0! (LibreOffice
#NUM!), a singular inverse is #NUM! (Err:502) and
MUNIT(0) is #VALUE! (Err:502). LibreOffice does
not evaluate computed criteria (Err:504) and does
not wildcard-match database criteria read from ODS;
Excel does both, and Sangam follows Excel. MUNIT
is Excel 2013, so it rides _xlfn. in XLSX (bare
reads #NAME? in LibreOffice) and bare in ODS; the
other fifteen are pre-2007 and ride bare.
"""
from __future__ import annotations

import io
import json
import math
import os
import subprocess
import sys
import zipfile
from pathlib import Path

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _book(formulas, extra=None):
    cells = {}
    data = [["Tree", "Height", "Age", "Yield"],
            ["Apple", 18, 20, 14], ["Pear", 12, 12, 10],
            ["Cherry", 13, 14, 9], ["Apple", 14, 15, 10],
            ["Pear", 9, 8, 8], ["Apple", 8, 9, 6],
            ["Fig", 5, 5, "text"]]
    for r, row in enumerate(data, 1):
        for c, value in enumerate(row):
            cells[f"{chr(65 + c)}{r}"] = {"v": str(value)}
    crit = {"F1": "Tree", "G1": "Height", "F2": "Apple",
            "G2": ">10",
            "F4": "Tree", "F5": "Apple", "F6": "Pear",
            "F8": "Tree", "G8": "Height", "F9": "Apple",
            "G9": ">10", "F10": "Pear", "G10": "<10",
            "F12": "Age", "F13": ">=12",
            "F15": "Tree", "F16": "Fig",
            "F18": "Tree", "F19": "Cherry",
            "F21": "Tall", "F22": "=B2>10",
            "F24": "Tree", "F25": "App*",
            "F27": "Tree", "G27": "Height", "F28": "Apple",
            "M1": "1", "N1": "2", "M2": "3", "N2": "4",
            "O1": "5", "P1": "6", "O2": "7", "P2": "8",
            "Q1": "1", "R1": "2", "Q2": "2", "R2": "4",
            "S1": "2", "T1": "0", "U1": "1",
            "S2": "1", "T2": "3", "U2": "2",
            "S3": "0", "T3": "1", "U3": "1"}
    for ref, value in crit.items():
        cells[ref] = {"v": value}
    if extra:
        cells.update(extra)
    for i, formula in enumerate(formulas, 1):
        cells[f"K{i}"] = {"v": formula}
    return {"sangam_sheet": 1, "sheets": [
        {"name": "Data", "cells": cells}]}


def _values(formulas, **kwargs):
    from backend.spreadsheet import evaluate_workbook
    values = evaluate_workbook(_book(formulas, **kwargs))[0]
    return [values.get(f"K{i}")
            for i in range(1, len(formulas) + 1)]


def _value(formula, **kwargs):
    return _values([formula], **kwargs)[0]


def _close(formula, expected, **kwargs):
    result = _value(formula, **kwargs)
    assert isinstance(result, (int, float)) \
        and not isinstance(result, bool), (formula, result)
    assert math.isclose(result, expected, rel_tol=1e-12), \
        (formula, result, expected)


# ----------------------------------------------------- database
def test_database_family():
    # Apple with Height > 10: yields 14 and 10
    # (all verified against LibreOffice).
    base = 'A1:D8,"Yield",F1:G2'
    assert _value(f"=DSUM({base})") == 24
    assert _value(f"=DAVERAGE({base})") == 12
    assert _value(f"=DCOUNT({base})") == 2
    assert _value(f"=DCOUNTA({base})") == 2
    assert _value(f"=DMAX({base})") == 14
    assert _value(f"=DMIN({base})") == 10
    assert _value(f"=DPRODUCT({base})") == 140
    _close(f"=DSTDEV({base})", 2.8284271247461903)
    assert _value(f"=DSTDEVP({base})") == 2
    assert _value(f"=DVAR({base})") == 8
    assert _value(f"=DVARP({base})") == 4
    # Field by number (truncating) or by label in
    # any case; a bad label or column is #VALUE!
    # (Excel; LibreOffice Err:504 for the label).
    assert _value('=DSUM(A1:D8,4,F1:G2)') == 24
    assert _value('=DSUM(A1:D8,4.9,F1:G2)') == 24
    assert _value('=DSUM(A1:D8,"yield",F1:G2)') == 24
    assert _value('=DSUM(A1:D8,"Nope",F1:G2)') == "#VALUE!"
    assert _value('=DSUM(A1:D8,5,F1:G2)') == "#VALUE!"
    assert _value('=DSUM(A1:D8,0,F1:G2)') == "#VALUE!"
    assert _value('=DSUM(A1:D8,"Yield")') == "#VALUE!"


def test_database_criteria_shapes():
    # OR rows, AND columns, a numeric comparison, a
    # wildcard and a blank criteria cell (all
    # verified; the wildcard from XLSX — LibreOffice
    # does not wildcard-match from ODS).
    assert _value('=DSUM(A1:D8,"Yield",F4:F6)') == 48
    assert _value('=DSUM(A1:D8,"Yield",F8:G10)') == 32
    assert _value('=DSUM(A1:D8,"Yield",F12:F13)') == 43
    assert _value('=DSUM(A1:D8,"Yield",F24:F25)') == 30
    assert _value('=DSUM(A1:D8,"Yield",F27:G28)') == 30
    # A header-only criteria range matches every
    # record; text in the field is skipped by the
    # numeric functions and counted by DCOUNTA.
    assert _value('=DSUM(A1:D8,"Yield",F27:G27)') == 57
    assert _value('=DCOUNT(A1:D8,"Yield",F27:G27)') == 6
    assert _value('=DCOUNTA(A1:D8,"Yield",F27:G27)') == 7
    assert _value('=DAVERAGE(A1:D8,"Yield",F27:G27)') == 9.5
    # DCOUNT counts numbers only; an omitted field
    # counts matching records (verified).
    assert _value('=DCOUNT(A1:D8,"Tree",F1:G2)') == 0
    assert _value('=DCOUNTA(A1:D8,"Tree",F1:G2)') == 2
    assert _value('=DCOUNT(A1:D8,,F1:G2)') == 2
    assert _value('=DCOUNTA(A1:D8,,F1:G2)') == 2
    assert _value('=DSUM(A1:D8,,F1:G2)') == "#VALUE!"
    # Computed criteria: an unmatched header whose
    # formula answers per record (Excel;
    # LibreOffice Err:504, verified). Height > 10
    # yields 14+10+9+10. A constant under an
    # unmatched header is #VALUE!.
    assert _value('=DSUM(A1:D8,"Yield",F21:F22)') == 43
    extra = {"F30": {"v": "Tall"}, "F31": {"v": "yes"}}
    assert _value('=DSUM(A1:D8,"Yield",F30:F31)',
                  extra=extra) == "#VALUE!"


def test_database_empty_and_dget():
    # Fig's yield is text: no numeric values.
    base = 'A1:D8,"Yield",F15:F16'
    assert _value(f"=DSUM({base})") == 0
    assert _value(f"=DAVERAGE({base})") == "#DIV/0!"
    assert _value(f"=DMAX({base})") == 0
    assert _value(f"=DMIN({base})") == 0
    assert _value(f"=DPRODUCT({base})") == 0
    # Spread of too few values is #DIV/0! (Excel;
    # LibreOffice #NUM!, verified).
    assert _value(f"=DSTDEVP({base})") == "#DIV/0!"
    assert _value('=DSTDEV(A1:D8,"Yield",F18:F19)') \
        == "#DIV/0!"
    assert _value('=DVAR(A1:D8,"Yield",F18:F19)') \
        == "#DIV/0!"
    # DGET: exactly one match answers its field,
    # none is #VALUE! (verified), several is #NUM!
    # (Excel; LibreOffice Err:502).
    assert _value('=DGET(A1:D8,"Yield",F18:F19)') == 9
    assert _value('=DGET(A1:D8,"Tree",F18:F19)') == "Cherry"
    assert _value(f"=DGET({base})") == "text"
    extra = {"F30": {"v": "Tree"}, "F31": {"v": "Nope"}}
    assert _value('=DGET(A1:D8,"Yield",F30:F31)',
                  extra=extra) == "#VALUE!"
    assert _value('=DGET(A1:D8,"Yield",F1:G2)') == "#NUM!"


def test_database_error_cells():
    # An error yield in a record the criteria
    # exclude never poisons the answer; in a
    # matching record it propagates, even for
    # DCOUNT/DCOUNTA (all verified).
    extra = {"D4": {"v": "=1/0"}}
    assert _value('=DSUM(A1:D8,"Yield",F1:G2)',
                  extra=extra) == 24
    assert _value('=DSUM(A1:D8,"Yield",F18:F19)',
                  extra=extra) == "#DIV/0!"
    assert _value('=DCOUNT(A1:D8,"Yield",F18:F19)',
                  extra=extra) == "#DIV/0!"
    assert _value('=DCOUNTA(A1:D8,"Yield",F18:F19)',
                  extra=extra) == "#DIV/0!"


# ------------------------------------------------------- matrix
def test_matrix_family():
    assert _value("=MDETERM(M1:N2)") == -2
    assert _value("=SUM(MMULT(M1:N2,O1:P2))") == 134
    assert _value("=INDEX(MMULT(M1:N2,O1:P2),1,1)") == 19
    assert _value("=INDEX(MMULT(M1:N2,O1:P2),2,2)") == 50
    _close("=INDEX(MINVERSE(M1:N2),1,1)", -2)
    _close("=INDEX(MINVERSE(M1:N2),1,2)", 1)
    _close("=INDEX(MINVERSE(M1:N2),2,1)", 1.5)
    _close("=INDEX(MINVERSE(M1:N2),2,2)", -0.5)
    assert _value("=MDETERM(S1:U3)") == 3
    _close("=INDEX(MINVERSE(S1:U3),1,1)", 1 / 3)
    assert _value("=INDEX(MINVERSE(S1:U3),3,3)") == 2
    assert _value("=SUM(MMULT(S1:U3,S1:U3))") == 41
    _close("=SUM(MMULT(M1:N2,MINVERSE(M1:N2)))", 2)
    # MUNIT truncates its size; 0 is #VALUE!
    # (Excel; LibreOffice Err:502, verified).
    assert _value("=INDEX(MUNIT(3),2,2)") == 1
    assert _value("=INDEX(MUNIT(3),1,2)") == 0
    assert _value("=SUM(MUNIT(3))") == 3
    assert _value("=INDEX(MUNIT(2.9),2,2)") == 1
    assert _value("=MUNIT(0)") == "#VALUE!"
    assert _value("=MUNIT(-2)") == "#VALUE!"


def test_matrix_errors_and_spill():
    # Singular: determinant 0 (verified), inverse
    # #NUM! (Excel; LibreOffice Err:502).
    assert _value("=MDETERM(Q1:R2)") == 0
    assert _value("=INDEX(MINVERSE(Q1:R2),1,1)") == "#NUM!"
    # Non-square and mismatched shapes are #VALUE!.
    assert _value("=MDETERM(M1:N3)") == "#VALUE!"
    assert _value("=INDEX(MINVERSE(S1:T3),1,1)") == "#VALUE!"
    assert _value("=INDEX(MMULT(M1:N2,M1:N3),1,1)") \
        == "#VALUE!"
    # Text (numeric text too) and blanks in a matrix
    # are #VALUE! (verified); TRUE reads as 1 and a
    # date as its serial (verified).
    extra = {"V1": {"v": '="2"'}, "W1": {"v": "2"},
             "V2": {"v": "3"}, "W2": {"v": "4"}}
    assert _value("=MDETERM(V1:W2)", extra=extra) \
        == "#VALUE!"
    extra = {"V1": {"v": "TRUE"}, "W1": {"v": "2"},
             "V2": {"v": "3"}, "W2": {"v": "4"}}
    assert _value("=MDETERM(V1:W2)", extra=extra) == -2
    # A matrix result spills into empty cells.
    from backend.spreadsheet import evaluate_workbook
    wb = _book(["=MMULT(M1:N2,O1:P2)"])
    values = evaluate_workbook(wb)[0]
    assert values["K1"] == 19
    assert values["L1"] == 22
    assert values["K2"] == 43
    assert values["L2"] == 50


# ------------------------------------------------- file spelling
def _file_wb():
    return _book([
        '=DSUM(A1:D8,"Yield",F1:G2)',
        '=DGET(A1:D8,"Yield",F18:F19)',
        "=MDETERM(M1:N2)",
        "=INDEX(MMULT(M1:N2,O1:P2),2,2)",
        "=INDEX(MINVERSE(M1:N2),2,1)",
        "=SUM(MUNIT(3))"])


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
    # MUNIT rides _xlfn. (bare reads #NAME? in
    # LibreOffice, verified); the rest ride bare.
    assert "_xlfn.MUNIT(" in text
    for spelled in ("DSUM(", "DGET(", "MDETERM(",
                    "MMULT(", "MINVERSE("):
        assert spelled in text, spelled
    assert "_xlfn.DSUM" not in text
    values = evaluate_workbook(import_xlsx(data))[0]
    assert values["K1"] == 24
    assert values["K2"] == 9
    assert values["K3"] == -2
    assert values["K4"] == 50
    assert math.isclose(values["K5"], 1.5)
    assert values["K6"] == 3


def test_ods_spelling_and_round_trip():
    from backend.spreadsheet import (
        evaluate_workbook,
        export_ods,
        import_ods,
    )
    data, _note = export_ods(_file_wb())
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        content = archive.read("content.xml").decode()
    # Everything rides bare in ODS, MUNIT included
    # (verified by LibreOffice conversion both
    # ways: it writes MUNIT bare there too).
    for spelled in ("DSUM(", "DGET(", "MDETERM(",
                    "MMULT(", "MINVERSE(", "MUNIT("):
        assert spelled in content, spelled
    assert "COM.MICROSOFT.MUNIT" not in content
    assert "_xlfn.MUNIT" not in content
    values = evaluate_workbook(import_ods(data))[0]
    assert values["K1"] == 24
    assert values["K3"] == -2
    assert values["K6"] == 3


def test_defined_name_cannot_shadow_new_functions():
    from backend.spreadsheet import defined_name_from_spec
    for name in ("DSUM", "DGET", "MMULT", "MINVERSE",
                 "MDETERM", "MUNIT"):
        result = defined_name_from_spec(
            {"name": name, "ref": "Data!$A$1"},
            [], ["Data"])
        assert "entry" not in result, name
        assert "formula word" in result["error"], name


def test_existing_defined_name_keeps_its_meaning():
    from backend.spreadsheet import evaluate_workbook
    wb = _book(["=Dsum(5)", "=Mmult(5)"])
    wb["names"] = [
        {"name": "Dsum", "ref": "LAMBDA(n,n+1000)"},
        {"name": "Mmult", "ref": "LAMBDA(n,n+2000)"}]
    values = evaluate_workbook(wb)[0]
    assert values["K1"] == 1005
    assert values["K2"] == 2005


# ------------------------------------------------------- JS mirror
def test_js_mirror_p44_family():
    script = """
import * as C from './mainfiles/frontend/js/features/create/spreadsheet_core.js';
const wb = JSON.parse(process.argv[1]);
const book = C.normalizeWorkbook(wb);
console.log(JSON.stringify(C.evaluateWorkbook(book)[0]));
"""
    formulas = [
        '=DSUM(A1:D8,"Yield",F1:G2)',
        '=DAVERAGE(A1:D8,"Yield",F1:G2)',
        '=DSTDEV(A1:D8,"Yield",F1:G2)',
        '=DSUM(A1:D8,"Yield",F4:F6)',
        '=DSUM(A1:D8,"Yield",F8:G10)',
        '=DSUM(A1:D8,"Yield",F21:F22)',
        '=DGET(A1:D8,"Yield",F18:F19)',
        '=DGET(A1:D8,"Yield",F1:G2)',
        '=DSUM(A1:D8,"Nope",F1:G2)',
        '=DCOUNT(A1:D8,,F1:G2)',
        '=DAVERAGE(A1:D8,"Yield",F15:F16)',
        '=DSTDEVP(A1:D8,"Yield",F15:F16)',
        "=MDETERM(M1:N2)",
        "=INDEX(MMULT(M1:N2,O1:P2),2,2)",
        "=INDEX(MINVERSE(M1:N2),1,1)",
        "=INDEX(MINVERSE(S1:U3),1,1)",
        "=MDETERM(Q1:R2)",
        "=INDEX(MINVERSE(Q1:R2),1,1)",
        "=SUM(MUNIT(3))",
        "=MUNIT(0)",
        "=MDETERM(M1:N3)"]
    wb = _book(formulas)
    result = subprocess.run(
        ["node", "--input-type=module", "-e", script,
         json.dumps(wb)],
        check=False, cwd=_ROOT, capture_output=True,
        text=True, timeout=60)
    assert result.returncode == 0, result.stderr
    values = json.loads(result.stdout)
    expected = [
        24, 12, 2.8284271247461903, 48, 32, 43, 9,
        "#NUM!", "#VALUE!", 2, "#DIV/0!", "#DIV/0!",
        -2.0, 50, -2.0, 1 / 3, 0, "#NUM!", 3, "#VALUE!",
        "#VALUE!"]
    for i, want in enumerate(expected, 1):
        got = values[f"K{i}"]
        if isinstance(want, float):
            assert math.isclose(got, want, rel_tol=1e-12), \
                (i, got, want)
        else:
            assert got == want, (i, got, want)
