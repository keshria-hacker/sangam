"""P47-OFFICE: the next recorded #NAME? family.

BESSELI/J/K/Y, DELTA, GESTEP, FREQUENCY and REPLACE
(pre-2007, bare in XLSX and ODS — verified calculating
in LibreOffice 24.2.7.2 both formats) plus EXPAND
(Excel 365, _xlfn._xlws.), which LibreOffice 24.2
reads #NAME? in every spelling (verified) and
preserves through conversion — its semantics follow
Excel's documented behaviour — and ENCODEURL (Excel
2013, _xlfn. in XLSX, COM.MICROSOFT. in ODS), which
LibreOffice calculates in both formats (verified;
bare reads #NAME?).
Ten functions in both engines (KNOWN_FUNCTIONS
461 -> 471).

Bessel values are the mathematically accurate ones:
LibreOffice/Excel BESSELK differs by about 1e-8
relative (their polynomial approximation), verified
against the series definition, so K assertions use a
1e-7 tolerance against the LibreOffice figures.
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
    "A4": {"v": "10"},
    "B1": {"v": "4"}, "B2": {"v": "5"},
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


def _close(formula, want, rel=1e-9):
    got = _value(formula)
    assert isinstance(got, (int, float)), (formula, got)
    assert math.isclose(got, want, rel_tol=rel,
                        abs_tol=1e-12), (formula, got, want)


# ------------------------------------------------------------- BESSEL*
def test_bessel_family():
    # Verified against LibreOffice 24.2.7.2.
    _close("=BESSELJ(1.5,2)", 0.232087672144215)
    _close("=BESSELI(1.5,2)", 0.337834618335681)
    _close("=BESSELY(1.5,2)", -0.932193759762974)
    # K: LibreOffice 0.583655970567253 is its own
    # approximation; the series value is accurate.
    _close("=BESSELK(1.5,2)", 0.583655970567253, rel=1e-7)
    _close("=BESSELJ(0,0)", 1)
    _close("=BESSELJ(0,1)", 0)
    _close("=BESSELI(0,0)", 1)
    # Order truncates; a blank reads 0 (verified).
    _close("=BESSELJ(1.5,2.9)", 0.232087672144215)
    _close("=BESSELJ(Z9,0)", 1)
    _close("=BESSELJ(1,Z9)", 0.765197686557967)
    # Negative x: J/I follow (-1)^n (verified).
    _close("=BESSELJ(-1.5,2)", 0.232087672144215)
    _close("=BESSELJ(-1.5,1)", -0.557936507910099)
    _close("=BESSELI(-1.5,2)", 0.337834618335681)
    # Larger arguments (asymptotic branch), verified.
    _close("=BESSELJ(20,2)", -0.160341351922998)
    _close("=BESSELY(20,2)", -0.0791917582456361)
    _close("=BESSELI(20,2)", 39312785.2210408, rel=1e-9)
    _close("=BESSELK(20,2)", 6.32954410081938e-10,
           rel=1e-7)
    _close("=BESSELJ(100,3)", 0.0762842017203317)
    _close("=BESSELY(100,3)", 0.0234457866877607)
    _close("=BESSELK(0.5,0)", 0.924419072100145,
           rel=1e-7)
    _close("=BESSELY(0.5,1)", -1.47147239267024)


def test_bessel_errors():
    # Excel: x <= 0 for K/Y and n < 0 are #NUM!
    # (LibreOffice Err:502, verified); text is #VALUE!.
    for formula in ("=BESSELK(0,1)", "=BESSELY(0,1)",
                    "=BESSELK(-1,1)", "=BESSELY(-1,1)",
                    "=BESSELJ(1.5,-1)"):
        assert _value(formula) == "#NUM!", formula
    for formula in ('=BESSELJ("x",1)', "=BESSELJ(1.5)",
                    "=BESSELJ(1.5,1,1)", "=BESSELJ()"):
        assert _value(formula) == "#VALUE!", formula
    assert _value("=BESSELJ(D1,1)") == "#DIV/0!"


# -------------------------------------------------------- DELTA/GESTEP
def test_delta_gestep():
    # Verified against LibreOffice.
    assert _value("=DELTA(5,5)") == 1
    assert _value("=DELTA(5,4)") == 0
    assert _value("=DELTA(5)") == 0
    assert _value("=DELTA(0)") == 1
    assert _value('=DELTA("5",5)') == 1
    assert _value("=DELTA(TRUE,1)") == 1
    assert _value("=DELTA(Z9,0)") == 1
    assert _value("=GESTEP(5,4)") == 1
    assert _value("=GESTEP(5,5)") == 1
    assert _value("=GESTEP(4,5)") == 0
    assert _value("=GESTEP(5)") == 1
    assert _value("=GESTEP(-1)") == 0
    assert _value("=GESTEP(Z9)") == 1
    for formula in ("=DELTA(C1,1)", "=DELTA()",
                    "=DELTA(1,1,1)", "=GESTEP(C1)"):
        assert _value(formula) == "#VALUE!", formula


# ------------------------------------------------------------ FREQUENCY
def test_frequency_family():
    # Bins 4 and 5 over 1,2,3,10: 3 / 0 / 1, a
    # vertical (bins+1) x 1 array (verified).
    assert _value("=INDEX(FREQUENCY(A1:A4,B1:B2),1)") == 3
    assert _value("=INDEX(FREQUENCY(A1:A4,B1:B2),2)") == 0
    assert _value("=INDEX(FREQUENCY(A1:A4,B1:B2),3)") == 1
    assert _value("=ROWS(FREQUENCY(A1:A4,B1:B2))") == 3
    assert _value("=COLUMNS(FREQUENCY(A1:A4,B1:B2))") == 1
    assert _value("=SUM(FREQUENCY(A1:A4,B1:B2))") == 4
    # Bins are read in ascending order however
    # written (verified with B2:B1).
    assert _value("=INDEX(FREQUENCY(A1:A4,B2:B1),1)") == 3
    assert _value("=INDEX(FREQUENCY(A1:A4,B2:B1),3)") == 1
    # A scalar bin and a scalar data value work.
    assert _value("=INDEX(FREQUENCY(A1:A4,2),1)") == 2
    assert _value("=INDEX(FREQUENCY(A1:A4,2),2)") == 2
    assert _value("=SUM(FREQUENCY(3,B1:B2))") == 1
    # In a range, text and blanks are ignored and a
    # boolean counts as 1 (verified: A1:C2 holds
    # 1,2,4,5,hi,TRUE -> 5 counted).
    assert _value("=SUM(FREQUENCY(A1:C2,B1:B2))") == 5
    # Text/blank bins in a range are ignored, so
    # C1:C2 (hi, TRUE) is one bin at 1 (verified).
    assert _value("=ROWS(FREQUENCY(A1:A4,C1:C2))") == 2
    assert _value("=INDEX(FREQUENCY(A1:A4,C1:C2),1)") == 1
    # The result spills in the grid.
    from backend.spreadsheet import evaluate_workbook
    wb = _book([], extra={
        "F1": {"v": "=FREQUENCY(A1:A4,B1:B2)"}})
    values = evaluate_workbook(wb)[0]
    assert values["F1"] == 3
    assert values["F2"] == 0
    assert values["F3"] == 1


def test_frequency_errors():
    # A scalar text/blank data or bin is #VALUE!
    # (verified); an error cell propagates.
    for formula in ("=FREQUENCY(E1,B1:B2)",
                    "=FREQUENCY(Z9,B1:B2)",
                    "=FREQUENCY(A1:A4,C1)",
                    "=FREQUENCY(A1:A4,Z9)",
                    "=FREQUENCY(A1:A4)",
                    "=FREQUENCY(A1:A4,B1:B2,1)"):
        assert _value(formula) == "#VALUE!", formula
    assert _value("=SUM(FREQUENCY(D1,B1:B2))") == "#DIV/0!"


# -------------------------------------------------------------- REPLACE
def test_replace_family():
    # Verified against LibreOffice.
    assert _value('=REPLACE("hello",2,3,"XYZ")') == "hXYZo"
    assert _value('=REPLACE("hello",10,2,"X")') == "helloX"
    assert _value('=REPLACE("hello",2,99,"X")') == "hX"
    assert _value('=REPLACE(12345,2,2,"X")') == "1X45"
    assert _value('=REPLACE("hello",2,2,99)') == "h99lo"
    # Start and count truncate.
    assert _value('=REPLACE("hello",2.9,1.9,"X")') == "hXllo"
    assert _value('=REPLACE("",1,1,"X")') == "X"
    assert _value('=REPLACE(Z9,1,1,"X")') == "X"
    # A zero count inserts.
    assert _value('=REPLACE("hello",2,0,"X")') == "hXello"
    assert _value('=REPLACE("hello","2","1","X")') == "hXllo"


def test_replace_errors():
    # Start under 1 or count under 0: Excel #VALUE!
    # (LibreOffice Err:502, verified).
    for formula in ('=REPLACE("hello",0,2,"X")',
                    '=REPLACE("hello",2,-1,"X")',
                    '=REPLACE("hello",2,1)',
                    '=REPLACE("hello",2,1,"X","Y")'):
        assert _value(formula) == "#VALUE!", formula


# --------------------------------------------------------------- EXPAND
def test_expand_family():
    # Excel documented behaviour; LibreOffice 24.2
    # reads EXPAND #NAME? (verified).
    assert _value("=INDEX(EXPAND(A1:B2,3,3),1,1)") == 1
    assert _value("=INDEX(EXPAND(A1:B2,3,3),2,2)") == 5
    assert _value("=ROWS(EXPAND(A1:B2,3,3))") == 3
    assert _value("=COLUMNS(EXPAND(A1:B2,3,3))") == 3
    # The pad defaults to #N/A.
    assert _value("=INDEX(EXPAND(A1:B2,3,3),3,3)") == "#N/A"
    assert _value("=INDEX(EXPAND(A1:B2,3,3),1,3)") == "#N/A"
    # The pad is a real error: ISNA sees it, SUM
    # propagates it and COUNT ignores it, as in
    # Excel.
    assert _value(
        "=ISNA(INDEX(EXPAND(A1:B2,3,3),3,3))") is True
    assert _value("=SUM(EXPAND(A1:B2,3,3))") == "#N/A"
    assert _value("=COUNT(EXPAND(A1:B2,3,3))") == 4
    # An entered pad fills the new cells.
    assert _value(
        '=INDEX(EXPAND(A1:B2,3,3,"-"),3,1)') == "-"
    assert _value("=SUM(EXPAND(A1:B2,3,3,0))") == 12
    # Omitted columns keep the current width; an
    # omitted rows argument keeps the height.
    assert _value("=COLUMNS(EXPAND(A1:B2,4))") == 2
    assert _value("=ROWS(EXPAND(A1:B2,,4))") == 2
    # A scalar expands from 1x1; the result spills.
    from backend.spreadsheet import evaluate_workbook
    wb = _book([], extra={
        "F1": {"v": '=EXPAND(A1:B2,3,2,"-")'}})
    values = evaluate_workbook(wb)[0]
    assert values["F1"] == 1 and values["G2"] == 5
    assert values["F3"] == "-" and values["G3"] == "-"


def test_expand_errors():
    # Shrinking is #VALUE! in Excel; the Sangam
    # 10,000-cell cap applies as with SEQUENCE.
    for formula in ("=EXPAND(A1:B2,1,2)",
                    "=EXPAND(A1:B2,2,1)",
                    "=EXPAND(A1:B2,0)",
                    "=EXPAND(A1:B2,200,200)",
                    "=EXPAND(A1:B2)",
                    "=EXPAND(A1:B2,3,3,0,0)"):
        assert _value(formula) == "#VALUE!", formula


# ------------------------------------------------------------ ENCODEURL
def test_encodeurl_family():
    # Excel documented behaviour; LibreOffice 24.2
    # calculates ENCODEURL under its _xlfn. /
    # COM.MICROSOFT. spellings (verified).
    assert _value('=ENCODEURL("a b&c")') == "a%20b%26c"
    assert _value(
        '=ENCODEURL("https://example.com/a b?x=1&y=2")') \
        == "https%3A%2F%2Fexample.com%2Fa%20b%3Fx%3D1%26y%3D2"
    # Unreserved characters pass through.
    assert _value('=ENCODEURL("Az09-_.~")') == "Az09-_.~"
    # Non-ASCII encodes as UTF-8 bytes.
    assert _value('=ENCODEURL("₹")') == "%E2%82%B9"
    assert _value("=ENCODEURL(123)") == "123"
    assert _value("=ENCODEURL(Z9)") == ""
    assert _value('=ENCODEURL("")') == ""
    # An array argument answers element by element.
    assert _value(
        '=INDEX(ENCODEURL(HSTACK("a b","c/d")),1,2)') \
        == "c%2Fd"
    for formula in ("=ENCODEURL()", '=ENCODEURL("a","b")'):
        assert _value(formula) == "#VALUE!", formula
    assert _value("=ENCODEURL(D1)") == "#DIV/0!"


# --------------------------------------------------------- file spelling
def _file_wb():
    return _book([
        "=BESSELJ(1.5,2)",
        "=DELTA(5,5)",
        "=INDEX(FREQUENCY(A1:A4,B1:B2),3)",
        '=REPLACE("hello",2,3,"XYZ")',
        "=SUM(EXPAND(A1:B2,3,3,0))",
        '=ENCODEURL("a b")'])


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
    # The pre-2007 family rides bare (LibreOffice
    # calculates it, verified); ENCODEURL rides
    # _xlfn. and EXPAND _xlfn._xlws. (Excel's
    # spellings; LibreOffice preserves both).
    assert "BESSELJ(" in text
    assert "_xlfn.BESSELJ" not in text
    assert "FREQUENCY(" in text
    assert "_xlfn.FREQUENCY" not in text
    assert "_xlfn.ENCODEURL(" in text
    assert "_xlfn._xlws.EXPAND(" in text
    values = evaluate_workbook(import_xlsx(data))[0]
    assert math.isclose(values["K1"], 0.232087672144215,
                        rel_tol=1e-9)
    assert values["K2"] == 1
    assert values["K3"] == 1
    assert values["K4"] == "hXYZo"
    assert values["K5"] == 12
    assert values["K6"] == "a%20b"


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
    # Bare in ODS for the pre-2007 family
    # (LibreOffice calculates it natively, verified);
    # ENCODEURL rides COM.MICROSOFT. there and
    # LibreOffice calculates it (verified); EXPAND
    # keeps its _xlfn._xlws. spelling so Sangam/
    # Excel read it back, and the export note names
    # it plainly.
    assert "BESSELJ(" in content
    assert "FREQUENCY(" in content
    assert "COM.MICROSOFT.ENCODEURL(" in content
    assert "_xlfn._xlws.EXPAND(" in content
    notes = export_notes(wb, "ods")
    assert any("EXPAND" in note for note in notes)
    assert not any("ENCODEURL" in note for note in notes)
    values = evaluate_workbook(import_ods(data))[0]
    assert values["K2"] == 1
    assert values["K4"] == "hXYZo"
    assert values["K5"] == 12
    assert values["K6"] == "a%20b"


def test_defined_name_cannot_shadow_new_functions():
    from backend.spreadsheet import defined_name_from_spec
    for name in ("BESSELJ", "DELTA", "FREQUENCY",
                 "REPLACE", "EXPAND", "ENCODEURL"):
        result = defined_name_from_spec(
            {"name": name, "ref": "Data!$A$1"},
            [], ["Data"])
        assert "entry" not in result, name
        assert "formula word" in result["error"], name


def test_existing_defined_name_keeps_its_meaning():
    from backend.spreadsheet import evaluate_workbook
    wb = _book(["=Delta(5)", "=Expand(5)"])
    wb["names"] = [
        {"name": "Delta", "ref": "LAMBDA(n,n+1000)"},
        {"name": "Expand", "ref": "LAMBDA(n,n+2000)"}]
    values = evaluate_workbook(wb)[0]
    assert values["K1"] == 1005
    assert values["K2"] == 2005


# ------------------------------------------------------------- JS mirror
def test_js_mirror_p47_family():
    script = """
import * as C from './mainfiles/frontend/js/features/create/spreadsheet_core.js';
const wb = JSON.parse(process.argv[1]);
const book = C.normalizeWorkbook(wb);
console.log(JSON.stringify(C.evaluateWorkbook(book)[0]));
"""
    formulas = [
        "=BESSELJ(1.5,2)",
        "=BESSELI(1.5,2)",
        "=BESSELK(1.5,2)",
        "=BESSELY(1.5,2)",
        "=BESSELK(0,1)",
        "=BESSELJ(20,2)",
        "=BESSELY(100,3)",
        "=DELTA(5,5)",
        "=GESTEP(4,5)",
        "=INDEX(FREQUENCY(A1:A4,B1:B2),1)",
        "=INDEX(FREQUENCY(A1:A4,B1:B2),3)",
        "=SUM(FREQUENCY(A1:C2,B1:B2))",
        '=REPLACE("hello",2,3,"XYZ")',
        '=REPLACE("hello",0,2,"X")',
        "=SUM(EXPAND(A1:B2,3,3,0))",
        "=INDEX(EXPAND(A1:B2,3,3),3,3)",
        "=EXPAND(A1:B2,1,2)",
        '=ENCODEURL("a b&c")',
        '=ENCODEURL("₹")']
    wb = _book(formulas)
    result = subprocess.run(
        ["node", "--input-type=module", "-e", script,
         json.dumps(wb)],
        check=False, cwd=_ROOT, capture_output=True,
        text=True, timeout=60)
    assert result.returncode == 0, result.stderr
    values = json.loads(result.stdout)
    expected = [
        0.232087672144215, 0.337834618335681,
        0.583655963256651, -0.932193759762974,
        "#NUM!", -0.160341351922998,
        0.0234457866877607, 1, 0, 3, 1, 5,
        "hXYZo", "#VALUE!", 12, "#N/A", "#VALUE!",
        "a%20b%26c", "%E2%82%B9"]
    for i, want in enumerate(expected, 1):
        got = values[f"K{i}"]
        if isinstance(want, float):
            assert math.isclose(got, want, rel_tol=1e-9), \
                (i, got, want)
        else:
            assert got == want, (i, got, want)
