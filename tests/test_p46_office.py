"""P46-OFFICE: the recorded tail from P45.

SUMX2MY2/SUMX2PY2/SUMXMY2, RANDARRAY and
ARRAYTOTEXT/VALUETOTEXT/NUMBERVALUE all read #NAME?
before. Seven functions in both engines
(KNOWN_FUNCTIONS 454 -> 461), closing the tail
P45 recorded.

SUMX* and NUMBERVALUE values verified against
LibreOffice 24.2.7.2 conversions both directions.
RANDARRAY/ARRAYTOTEXT/VALUETOTEXT read #NAME? in
LibreOffice 24.2 in every spelling and format
(verified), so their semantics follow Excel's
documented behaviour; LibreOffice still preserves
their formulas through XLSX<->ODS conversion and
Sangam re-imports them calculating (verified).
Where Excel and LibreOffice differ on NUMBERVALUE,
Excel wins: empty text is 0 (LibreOffice #VALUE!),
only a separator's first character counts
(LibreOffice Err:502), and omitted separators are
"." and "," (LibreOffice reads its locale).
SUMX* ride bare in XLSX and ODS; NUMBERVALUE rides
_xlfn. in XLSX and bare in ODS; RANDARRAY rides
_xlfn._xlws. and ARRAYTOTEXT/VALUETOTEXT _xlfn.,
preserved under those spellings in ODS with the
export note naming them (all verified).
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

_EXTRA = {
    "A1": {"v": "1"}, "A2": {"v": "2"}, "A3": {"v": "3"},
    "B1": {"v": "4"}, "B2": {"v": "5"}, "B3": {"v": "6"},
    "C1": {"v": "hi"}, "C2": {"v": "TRUE"},
    "D1": {"v": "=1/0"}, "E1": {"v": "03"},
}


def _book(formulas, extra=None):
    cells = dict(_EXTRA)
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


# ------------------------------------------------------------ SUMX*
def test_sumx_family():
    # All verified against LibreOffice.
    assert _value("=SUMXMY2(A1:A3,B1:B3)") == 27
    assert _value("=SUMX2MY2(A1:A3,B1:B3)") == -63
    assert _value("=SUMX2PY2(A1:A3,B1:B3)") == 91
    assert _value("=SUMXMY2(3,4)") == 1
    assert _value('=SUMXMY2("3","4")') == 1
    assert _value("=SUMXMY2(TRUE,FALSE)") == 1
    # Numeric text counts (E1 is the code "03").
    assert _value("=SUMXMY2(E1,B1)") == 1
    # An empty cell is 0, a boolean in a range counts.
    assert _value("=SUMXMY2(Z1,B1)") == 16
    assert _value("=SUMXMY2(C2,B1)") == 9


def test_sumx_errors():
    # Shape mismatch and plain text are #VALUE!
    # (verified; plain text is not SUMPRODUCT's 0),
    # an error cell propagates.
    assert _value("=SUMXMY2(A1:A2,B1:B3)") == "#VALUE!"
    assert _value("=SUMXMY2(A1:B1,A1:A2)") == "#VALUE!"
    assert _value("=SUMXMY2(C1,B1)") == "#VALUE!"
    assert _value('=SUMXMY2("x",1)') == "#VALUE!"
    assert _value("=SUMXMY2(D1,B1)") == "#DIV/0!"
    assert _value("=SUMXMY2(A1:A3)") == "#VALUE!"
    assert _value("=SUMXMY2(A1:A3,B1:B3,B1:B3)") \
        == "#VALUE!"


# ------------------------------------------------------- NUMBERVALUE
def test_numbervalue_family():
    assert _value('=NUMBERVALUE("1,000.5")') == 1000.5
    # Explicit separators, verified in LibreOffice.
    assert _value('=NUMBERVALUE("1.000,5",",",".")') \
        == 1000.5
    assert _value('=NUMBERVALUE("1,25,50,000")') \
        == 12550000
    assert _value('=NUMBERVALUE("50%")') == 0.5
    assert _value('=NUMBERVALUE("50%%")') == 0.005
    # Spaces are ignored even in the middle.
    assert _value('=NUMBERVALUE(" 1 000 ")') == 1000
    assert _value('=NUMBERVALUE("-1,000")') == -1000
    assert _value('=NUMBERVALUE("1e3")') == 1000
    assert _value('=NUMBERVALUE("1.5e-2")') == 0.015
    assert _value('=NUMBERVALUE(".5")') == 0.5
    assert _value('=NUMBERVALUE("5.")') == 5
    # Empty text is 0 in Excel (LibreOffice #VALUE!).
    assert _value('=NUMBERVALUE("")') == 0
    assert _value("=NUMBERVALUE(Z9)") == 0
    # A non-text value passes through (TRUE verified
    # in LibreOffice).
    assert _value("=NUMBERVALUE(5)") == 5
    assert _value("=NUMBERVALUE(TRUE)") is True
    # Only a separator's first character counts
    # (Excel; LibreOffice Err:502).
    assert _value('=NUMBERVALUE("1,000.5","..",",,")') \
        == 1000.5
    # An array argument answers element by element.
    assert _value(
        '=SUM(NUMBERVALUE(HSTACK("1,000","2.5")))') \
        == 1002.5


def test_numbervalue_errors():
    for formula in (
            '=NUMBERVALUE("abc")',
            '=NUMBERVALUE("$1,000")',
            '=NUMBERVALUE("1.5,5")',
            '=NUMBERVALUE("1..5")',
            '=NUMBERVALUE("50%5")',
            '=NUMBERVALUE("(1,000)")',
            '=NUMBERVALUE("1,000.5",",",",")',
            '=NUMBERVALUE("1,000.5","")',
            '=NUMBERVALUE("1,000.5",5)',
            "=NUMBERVALUE()",
            '=NUMBERVALUE("1",".",".",",")'):
        assert _value(formula) == "#VALUE!", formula


# ------------------------------------------- ARRAYTOTEXT/VALUETOTEXT
def test_valuetotext_family():
    assert _value("=VALUETOTEXT(123)") == "123"
    assert _value("=VALUETOTEXT(123,1)") == "123"
    assert _value('=VALUETOTEXT("hi")') == "hi"
    # Strict format quotes text, not numbers/logicals.
    assert _value('=VALUETOTEXT("hi",1)') == '"hi"'
    assert _value("=VALUETOTEXT(C1,1)") == '"hi"'
    assert _value("=VALUETOTEXT(TRUE,1)") == "TRUE"
    assert _value("=VALUETOTEXT(1/3)") \
        == "0.333333333333333"
    # An error renders as its code text.
    assert _value("=VALUETOTEXT(D1)") == "#DIV/0!"
    assert _value("=VALUETOTEXT(NA(),1)") == "#N/A"
    # A blank is empty text in both formats.
    assert _value("=VALUETOTEXT(Z9)") == ""
    assert _value("=VALUETOTEXT(Z9,1)") == ""
    # An array argument answers element by element.
    assert _value("=INDEX(VALUETOTEXT(A1:B2,1),2,1)") \
        == "2"
    assert _value("=VALUETOTEXT(5,2)") == "#VALUE!"
    assert _value("=VALUETOTEXT()") == "#VALUE!"


def test_arraytotext_family():
    # Concise: comma-and-space list, row by row.
    assert _value("=ARRAYTOTEXT(A1:B2)") == "1, 4, 2, 5"
    assert _value("=ARRAYTOTEXT(A1:C2)") \
        == "1, 4, hi, 2, 5, TRUE"
    # Strict: braces, commas across, semicolons down,
    # text quoted.
    assert _value("=ARRAYTOTEXT(A1:B2,1)") == "{1,4;2,5}"
    assert _value("=ARRAYTOTEXT(A1:C2,1)") \
        == '{1,4,"hi";2,5,TRUE}'
    assert _value("=ARRAYTOTEXT(5,1)") == "{5}"
    assert _value('=ARRAYTOTEXT("",1)') == '{""}'
    # An error element renders as its code text.
    assert _value("=ARRAYTOTEXT(D1)") == "#DIV/0!"
    assert _value("=ARRAYTOTEXT(SEQUENCE(2,2),1)") \
        == "{1,2;3,4}"
    # A lone blank is #VALUE! in Excel.
    assert _value("=ARRAYTOTEXT(Z9)") == "#VALUE!"
    assert _value("=ARRAYTOTEXT(Z9,1)") == "#VALUE!"
    assert _value("=ARRAYTOTEXT(5,2)") == "#VALUE!"


# --------------------------------------------------------- RANDARRAY
def test_randarray_family():
    # Equal bounds make the draw deterministic; the
    # shape and bounds are what is asserted, never a
    # faked fixed draw.
    assert _value("=SUM(RANDARRAY(3,2,5,5,TRUE))") == 30
    assert _value("=SUM(RANDARRAY(2,2,5,5))") == 20
    assert _value("=INDEX(RANDARRAY(2,3,7,7,TRUE),2,3)") \
        == 7
    assert _value("=SUM(RANDARRAY(,,3,3,TRUE))") == 3
    assert _value("=ROWS(RANDARRAY(4,2,1,1,TRUE))") == 4
    assert _value("=COLUMNS(RANDARRAY(4,2,1,1,TRUE))") \
        == 2
    # A real draw stays inside its bounds, whole
    # numbers whole.
    draw = _value("=RANDARRAY(1,1,1,6,TRUE)")
    assert draw in (1, 2, 3, 4, 5, 6)
    decimal = _value("=RANDARRAY()")
    assert 0 <= decimal < 1


def test_randarray_errors():
    # Rows/columns under 1 or a blank reference are
    # #CALC! in Excel; min past max and a fractional
    # bound with whole numbers are #VALUE!.
    assert _value("=RANDARRAY(0)") == "#CALC!"
    assert _value("=RANDARRAY(1,0)") == "#CALC!"
    assert _value("=RANDARRAY(Z9)") == "#CALC!"
    assert _value("=RANDARRAY(1,1,5,1)") == "#VALUE!"
    assert _value("=RANDARRAY(1,1,0.5,5,TRUE)") \
        == "#VALUE!"
    assert _value("=RANDARRAY(1,1,0,1,TRUE,TRUE)") \
        == "#VALUE!"


# ----------------------------------------------------- file spelling
def _file_wb():
    return _book([
        "=SUMXMY2(A1:A3,B1:B3)",
        '=NUMBERVALUE("1,000.5",".",",")',
        "=ARRAYTOTEXT(A1:B2,1)",
        "=VALUETOTEXT(C1,1)",
        "=SUM(RANDARRAY(2,2,5,5,TRUE))"])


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
    # SUMX* ride bare; NUMBERVALUE/ARRAYTOTEXT/
    # VALUETOTEXT ride _xlfn. and RANDARRAY
    # _xlfn._xlws. (verified: LibreOffice calculates
    # SUMX* and _xlfn.NUMBERVALUE, reads the other
    # three #NAME? in every spelling, and preserves
    # all five through conversion).
    assert "SUMXMY2(" in text
    assert "_xlfn.SUMXMY2" not in text
    assert "_xlfn.NUMBERVALUE(" in text
    assert "_xlfn.ARRAYTOTEXT(" in text
    assert "_xlfn.VALUETOTEXT(" in text
    assert "_xlfn._xlws.RANDARRAY(" in text
    values = evaluate_workbook(import_xlsx(data))[0]
    assert values["K1"] == 27
    assert values["K2"] == 1000.5
    assert values["K3"] == "{1,4;2,5}"
    assert values["K4"] == '"hi"'
    assert values["K5"] == 20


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
    # SUMX* and NUMBERVALUE ride bare in ODS
    # (LibreOffice calculates both natively,
    # verified); the other three keep their _xlfn.
    # spellings so Sangam/Excel read them back, and
    # the export note names them plainly.
    assert "SUMXMY2(" in content
    assert "NUMBERVALUE(" in content
    assert "COM.MICROSOFT.NUMBERVALUE" not in content
    assert "_xlfn.ARRAYTOTEXT(" in content
    assert "_xlfn.VALUETOTEXT(" in content
    assert "_xlfn._xlws.RANDARRAY(" in content
    notes = export_notes(wb, "ods")
    assert any("RANDARRAY" in note for note in notes)
    values = evaluate_workbook(import_ods(data))[0]
    assert values["K1"] == 27
    assert values["K2"] == 1000.5
    assert values["K3"] == "{1,4;2,5}"
    assert values["K5"] == 20


def test_defined_name_cannot_shadow_new_functions():
    from backend.spreadsheet import defined_name_from_spec
    for name in ("SUMXMY2", "RANDARRAY", "ARRAYTOTEXT",
                 "VALUETOTEXT", "NUMBERVALUE"):
        result = defined_name_from_spec(
            {"name": name, "ref": "Data!$A$1"},
            [], ["Data"])
        assert "entry" not in result, name
        assert "formula word" in result["error"], name


def test_existing_defined_name_keeps_its_meaning():
    from backend.spreadsheet import evaluate_workbook
    wb = _book(["=Numbervalue(5)", "=Sumxmy2(5)"])
    wb["names"] = [
        {"name": "Numbervalue",
         "ref": "LAMBDA(n,n+1000)"},
        {"name": "Sumxmy2", "ref": "LAMBDA(n,n+2000)"}]
    values = evaluate_workbook(wb)[0]
    assert values["K1"] == 1005
    assert values["K2"] == 2005


# ------------------------------------------------------- JS mirror
def test_js_mirror_p46_family():
    script = """
import * as C from './mainfiles/frontend/js/features/create/spreadsheet_core.js';
const wb = JSON.parse(process.argv[1]);
const book = C.normalizeWorkbook(wb);
console.log(JSON.stringify(C.evaluateWorkbook(book)[0]));
"""
    formulas = [
        "=SUMXMY2(A1:A3,B1:B3)",
        "=SUMX2MY2(A1:A3,B1:B3)",
        "=SUMX2PY2(A1:A3,B1:B3)",
        "=SUMXMY2(C1,B1)",
        '=NUMBERVALUE("1,000.5")',
        '=NUMBERVALUE("1.000,5",",",".")',
        '=NUMBERVALUE("")',
        '=NUMBERVALUE("50%%")',
        '=NUMBERVALUE("abc")',
        "=VALUETOTEXT(C1,1)",
        "=VALUETOTEXT(D1)",
        "=VALUETOTEXT(1/3)",
        "=ARRAYTOTEXT(A1:B2)",
        "=ARRAYTOTEXT(A1:C2,1)",
        "=ARRAYTOTEXT(Z9)",
        "=SUM(RANDARRAY(3,2,5,5,TRUE))",
        "=RANDARRAY(0)",
        "=RANDARRAY(1,1,5,1)",
        '=SUM(NUMBERVALUE(HSTACK("1,000","2.5")))']
    wb = _book(formulas)
    result = subprocess.run(
        ["node", "--input-type=module", "-e", script,
         json.dumps(wb)],
        check=False, cwd=_ROOT, capture_output=True,
        text=True, timeout=60)
    assert result.returncode == 0, result.stderr
    values = json.loads(result.stdout)
    expected = [
        27, -63, 91, "#VALUE!", 1000.5, 1000.5, 0, 0.005,
        "#VALUE!", '"hi"', "#DIV/0!", "0.333333333333333",
        "1, 4, 2, 5", '{1,4,"hi";2,5,TRUE}', "#VALUE!",
        30, "#CALC!", "#VALUE!", 1002.5]
    for i, want in enumerate(expected, 1):
        got = values[f"K{i}"]
        if isinstance(want, float):
            assert math.isclose(got, want, rel_tol=1e-12), \
                (i, got, want)
        else:
            assert got == want, (i, got, want)
