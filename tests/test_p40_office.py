"""P40-OFFICE: regression + hyperbolic/math/text tail.

The P39-recorded leftovers named regression
(SLOPE/INTERCEPT/CORREL/FORECAST/TREND/LINEST) and the
remaining math/text tail (SINH family, ROMAN/ARABIC,
BASE/DECIMAL, BIT*). This batch builds those 48
functions in both engines: SLOPE, INTERCEPT, CORREL,
RSQ, STEYX, FORECAST, FORECAST.LINEAR, TREND, GROWTH,
LINEST, LOGEST, COVAR, COVARIANCE.P/.S, STANDARDIZE,
FISHER, FISHERINV, SINH, COSH, TANH, ASINH, ACOSH,
ATANH, SEC, CSC, COT, SECH, CSCH, COTH, ACOT, ACOTH,
SQRTPI, FACTDOUBLE, MULTINOMIAL, SERIESSUM, COMBINA,
PERMUTATIONA, ROMAN, ARABIC, BASE, DECIMAL, BITAND,
BITOR, BITXOR, BITLSHIFT, BITRSHIFT, UNICHAR, UNICODE.

Expected values verified against LibreOffice 24.2.7.2
conversions both directions. Where Excel and
LibreOffice differ, Excel wins: error codes (#DIV/0! /
#NUM! / #VALUE! where LibreOffice spells Err:502 or
#VALUE!), the BIT shift ceiling of 2^48-1, the BASE
minimum-length cap of 255, UNICHAR surrogates, and
ARABIC's leading minus. FORECAST.LINEAR, COVARIANCE.P/.S,
SEC/CSC/COT/SECH/CSCH/COTH/ACOT/ACOTH, COMBINA,
PERMUTATIONA, ARABIC, BASE, DECIMAL, BIT* and
UNICHAR/UNICODE ride _xlfn. in XLSX (bare they read
#NAME? in LibreOffice, verified); in ODS only
FORECAST.LINEAR and COVARIANCE.P/.S ride
COM.MICROSOFT.*, the rest are native there (verified).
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


def _cells():
    cells = {}
    for col, vals in (("A", [1, 2, 3, 4, 5, 6]),
                      ("B", [2, 4, 5, 4, 5, 7]),
                      ("D", [1, 2, 3, 4, 5, 6]),
                      ("E", [0, 1, 1, 2, 3, 3]),
                      ("F", [3, 5, 6, 8, 10, 11])):
        for i, v in enumerate(vals, 1):
            cells[f"{col}{i}"] = {"v": str(v)}
    # Text/blank pairing: only (1,10) and (4,40) count.
    cells.update({"H1": {"v": "1"}, "I1": {"v": "10"},
                  "H2": {"v": "x"}, "I2": {"v": "20"},
                  "H3": {"v": "3"}, "I4": {"v": "40"},
                  "H4": {"v": "4"}})
    return cells


def _book(formulas, extra=None):
    cells = _cells()
    if extra:
        cells.update(extra)
    for i, formula in enumerate(formulas, 1):
        cells[f"K{i}"] = {"v": formula}
    return {"sangam_sheet": 1, "sheets": [
        {"name": "Data", "cells": cells}]}


def _value(formula):
    from backend.spreadsheet import evaluate_workbook
    return evaluate_workbook(_book([formula]))[0].get("K1")


def _close(formula, expected):
    result = _value(formula)
    assert isinstance(result, (int, float)) \
        and not isinstance(result, bool), (formula, result)
    assert math.isclose(result, expected, rel_tol=1e-12), \
        (formula, result, expected)


# ------------------------------------------------ regression
def test_simple_regression_pairs():
    _close("=SLOPE(B1:B6,A1:A6)", 0.771428571428572)
    assert _value("=INTERCEPT(B1:B6,A1:A6)") == 1.8 or \
        math.isclose(_value("=INTERCEPT(B1:B6,A1:A6)"), 1.8)
    _close("=CORREL(B1:B6,A1:A6)", 0.87831006565368)
    _close("=RSQ(B1:B6,A1:A6)", 0.771428571428572)
    _close("=STEYX(B1:B6,A1:A6)", 0.87831006565368)
    assert _value("=FORECAST(7,B1:B6,A1:A6)") == 7.2
    assert _value("=FORECAST.LINEAR(7,B1:B6,A1:A6)") == 7.2
    # A pair with text/blank on either side is dropped.
    assert _value("=SLOPE(I1:I4,H1:H4)") == 10
    # Different shapes are #N/A (Excel; LibreOffice
    # Err:502, verified), no spread is #DIV/0!.
    assert _value("=CORREL(A1:A3,B1:B2)") == "#N/A"
    assert _value("=SLOPE(B1:B1,A1:A1)") == "#DIV/0!"
    assert _value("=INTERCEPT(B1:B1,A1:A1)") == "#DIV/0!"
    assert _value("=STEYX(B1:B2,A1:A2)") == "#DIV/0!"
    assert _value("=CORREL(A1:A6,A1:A6)") == 1


def test_covariance_standardize_fisher():
    assert _value("=COVAR(B1:B6,A1:A6)") == 2.25
    assert _value("=COVARIANCE.P(B1:B6,A1:A6)") == 2.25
    assert _value("=COVARIANCE.S(B1:B6,A1:A6)") == 2.7
    assert _value("=COVAR(B1:B1,A1:A1)") == 0
    assert _value("=COVARIANCE.S(B1:B1,A1:A1)") == "#DIV/0!"
    _close("=STANDARDIZE(5,4.5,1.5)", 1 / 3)
    assert _value("=STANDARDIZE(5,4,0)") == "#NUM!"
    _close("=FISHER(0.5)", 0.549306144334055)
    _close("=FISHERINV(0.5)", 0.46211715726001)
    assert _value("=FISHER(1)") == "#NUM!"
    assert _value("=FISHER(-1)") == "#NUM!"


def test_trend_growth():
    _close("=INDEX(TREND(B1:B6,A1:A6,A1:A6),3)",
           4.11428571428571)
    _close("=INDEX(TREND(B1:B6,A1:A6),1)", 2.57142857142857)
    _close("=INDEX(TREND(B1:B6),2)", 3.34285714285714)
    _close("=INDEX(TREND(B1:B6,A1:A6,7),1)", 7.2)
    _close("=INDEX(GROWTH(B1:B6,A1:A6,A1:A6),2)",
           3.16086117795442)
    _close("=INDEX(GROWTH(B1:B6),1)", 2.60941828376127)
    _close("=INDEX(TREND(B1:B6,A1:A6,A1:A6,FALSE),1)",
           1.18681318681319)
    _close("=INDEX(GROWTH(B1:B6,A1:A6,A1:A6,FALSE),1)",
           1.4460154974062)
    # Multiple variables: F = 2 + D + E exactly.
    _close("=INDEX(TREND(F1:F6,D1:E6,D1:E6),3)", 6)


def test_linest_logest_stats():
    stats = "LINEST(B1:B6,A1:A6,TRUE,TRUE)"
    _close(f"=INDEX({stats},1,1)", 0.771428571428572)
    _close(f"=INDEX({stats},1,2)", 1.8)
    _close(f"=INDEX({stats},2,1)", 0.20995626366713)
    _close(f"=INDEX({stats},2,2)", 0.817662172643096)
    _close(f"=INDEX({stats},3,1)", 0.771428571428572)
    _close(f"=INDEX({stats},3,2)", 0.87831006565368)
    _close(f"=INDEX({stats},4,1)", 13.5)
    assert _value(f"=INDEX({stats},4,2)") == 4
    _close(f"=INDEX({stats},5,1)", 10.4142857142857)
    _close(f"=INDEX({stats},5,2)", 3.08571428571429)
    # No constant: intercept 0, its error #N/A, df 5.
    free = "LINEST(B1:B6,A1:A6,FALSE,TRUE)"
    _close(f"=INDEX({free},1,1)", 1.18681318681319)
    assert _value(f"=INDEX({free},1,2)") == 0
    assert _value(f"=INDEX({free},2,2)") == "#N/A"
    _close(f"=INDEX({free},3,1)", 0.949450549450549)
    assert _value(f"=INDEX({free},4,2)") == 5
    # Two points fit exactly: se/sey 0, F #N/A, df 0.
    two = "LINEST(B1:B2,A1:A2,TRUE,TRUE)"
    assert _value(f"=INDEX({two},2,1)") == 0
    assert _value(f"=INDEX({two},4,1)") == "#N/A"
    assert _value(f"=INDEX({two},4,2)") == 0
    # Multiple regression, exact fit F = 2 + D + E:
    # coefficients read back in reverse variable order.
    _close("=INDEX(LINEST(F1:F6,D1:E6),1,1)", 1)
    _close("=INDEX(LINEST(F1:F6,D1:E6),1,2)", 1)
    _close("=INDEX(LINEST(F1:F6,D1:E6),1,3)", 2)
    # LOGEST exponentiates coefficients, stats stay in
    # log space (verified).
    _close("=INDEX(LOGEST(B1:B6,A1:A6),1,1)",
           1.21132790309045)
    _close("=INDEX(LOGEST(B1:B6,A1:A6),1,2)",
           2.15417995169095)
    _close("=INDEX(LOGEST(B1:B6,A1:A6,TRUE,TRUE),2,1)",
           0.0577785514992675)
    _close("=INDEX(LOGEST(B1:B6,A1:A6,TRUE,TRUE),3,1)",
           0.733511680938574)


def test_regression_arrays_spill():
    from backend.spreadsheet import evaluate_workbook
    wb = _book([])
    wb["sheets"][0]["cells"]["K1"] = {
        "v": "=LINEST(B1:B6,A1:A6,TRUE,TRUE)"}
    wb["sheets"][0]["cells"]["K7"] = {
        "v": "=TREND(B1:B6,A1:A6,A1:A6)"}
    values = evaluate_workbook(wb)[0]
    _close_cell(values["K1"], 0.771428571428572)
    _close_cell(values["L1"], 1.8)
    _close_cell(values["K5"], 10.4142857142857)
    _close_cell(values["K9"], 4.11428571428571)


def _close_cell(result, expected):
    assert math.isclose(result, expected, rel_tol=1e-12), \
        (result, expected)


# ------------------------------------------------ scalar tail
def test_hyperbolic_and_reciprocal_trig():
    _close("=SINH(1)", 1.1752011936438)
    _close("=COSH(1)", 1.54308063481524)
    _close("=TANH(1)", 0.761594155955765)
    _close("=ASINH(1)", 0.881373587019543)
    _close("=ACOSH(2)", 1.31695789692482)
    _close("=ATANH(0.5)", 0.549306144334055)
    assert _value("=ACOSH(0.5)") == "#NUM!"
    assert _value("=ATANH(1)") == "#NUM!"
    assert _value("=SEC(0)") == 1
    _close("=CSC(1)", 1.18839510577812)
    _close("=COT(1)", 0.642092615934331)
    assert _value("=SECH(0)") == 1
    _close("=CSCH(1)", 0.850918128239322)
    _close("=COTH(1)", 1.31303528549933)
    _close("=ACOT(1)", 0.785398163397448)
    _close("=ACOT(0)", math.pi / 2)
    _close("=ACOTH(2)", 0.549306144334055)
    assert _value("=ACOTH(1)") == "#NUM!"
    assert _value("=COT(0)") == "#DIV/0!"
    assert _value("=CSC(0)") == "#DIV/0!"
    assert _value("=COTH(0)") == "#DIV/0!"


def test_math_tail():
    _close("=SQRTPI(2)", 2.506628274631)
    assert _value("=SQRTPI(-1)") == "#NUM!"
    assert _value("=FACTDOUBLE(7)") == 105
    assert _value("=FACTDOUBLE(8)") == 384
    assert _value("=FACTDOUBLE(0)") == 1
    assert _value("=FACTDOUBLE(-1)") == "#NUM!"
    assert _value("=MULTINOMIAL(2,3,4)") == 1260
    assert _value("=MULTINOMIAL(2,-1)") == "#NUM!"
    assert _value("=SERIESSUM(2,1,2,A1:A3)") == 114
    assert _value("=COMBINA(4,3)") == 20
    assert _value("=PERMUTATIONA(4,3)") == 64
    assert _value("=COMBINA(4,0)") == 1
    assert _value("=COMBINA(0,0)") == 0
    assert _value("=COMBINA(0,1)") == "#NUM!"
    assert _value("=PERMUTATIONA(0,0)") == 1


def test_roman_arabic():
    assert _value("=ROMAN(499)") == "CDXCIX"
    assert _value("=ROMAN(499,1)") == "LDVLIV"
    assert _value("=ROMAN(499,2)") == "XDIX"
    assert _value("=ROMAN(499,3)") == "VDIV"
    assert _value("=ROMAN(499,4)") == "ID"
    assert _value("=ROMAN(999,1)") == "LMVLIV"
    assert _value("=ROMAN(999,4)") == "IM"
    assert _value("=ROMAN(45,1)") == "VL"
    assert _value("=ROMAN(0)") == ""
    assert _value("=ROMAN(4000)") == "#VALUE!"
    assert _value("=ROMAN(-5)") == "#VALUE!"
    assert _value("=ROMAN(499,5)") == "#VALUE!"
    assert _value('=ARABIC("MCMXCIV")') == 1994
    assert _value('=ARABIC("iv")') == 4
    assert _value('=ARABIC("IIII")') == 4
    assert _value('=ARABIC("ID")') == 499
    assert _value('=ARABIC("")') == 0
    # Excel allows a leading minus (LibreOffice refuses).
    assert _value('=ARABIC("-LV")') == -55
    assert _value('=ARABIC("VX")') == "#VALUE!"
    assert _value('=ARABIC("ABC")') == "#VALUE!"


def test_base_decimal_bit_unicode():
    assert _value("=BASE(255,16)") == "FF"
    assert _value("=BASE(255,16,4)") == "00FF"
    assert _value("=BASE(0,2)") == "0"
    assert _value("=BASE(-1,2)") == "#NUM!"
    assert _value("=BASE(255,37)") == "#NUM!"
    assert _value("=BASE(255,16,300)") == "#VALUE!"
    assert _value('=DECIMAL("FF",16)') == 255
    assert _value('=DECIMAL("ff",16)') == 255
    assert _value('=DECIMAL("2",2)') == "#NUM!"
    assert _value("=BITAND(5,3)") == 1
    assert _value("=BITOR(5,3)") == 7
    assert _value("=BITXOR(5,3)") == 6
    assert _value("=BITLSHIFT(5,2)") == 20
    assert _value("=BITRSHIFT(5,1)") == 2
    assert _value("=BITLSHIFT(8,-1)") == 4
    assert _value("=BITRSHIFT(8,-1)") == 16
    assert _value("=BITAND(-1,3)") == "#NUM!"
    # Excel caps BIT results at 2^48-1 (LibreOffice
    # answers 2^48 here, verified — Excel wins).
    assert _value("=BITLSHIFT(1,47)") == 140737488355328
    assert _value("=BITLSHIFT(1,48)") == "#NUM!"
    assert _value("=UNICHAR(8364)") == "€"
    assert _value('=UNICODE("€")') == 8364
    assert _value("=UNICHAR(128512)") == "\U0001F600"
    assert _value('=UNICODE("\U0001F600x")') == 128512
    assert _value("=UNICHAR(0)") == "#VALUE!"
    assert _value("=UNICHAR(55296)") == "#VALUE!"
    assert _value('=UNICODE("")') == "#VALUE!"


# ------------------------------------------------ file spelling
def _file_wb():
    return _book([
        "=SLOPE(B1:B6,A1:A6)",
        "=FORECAST.LINEAR(7,B1:B6,A1:A6)",
        "=INDEX(LINEST(B1:B6,A1:A6,TRUE,TRUE),2,1)",
        "=SEC(0)", "=COMBINA(4,3)", '=ARABIC("ID")',
        "=BASE(255,16,4)", "=BITAND(5,3)",
        "=UNICHAR(8364)", "=COVARIANCE.S(B1:B6,A1:A6)",
        "=ROMAN(499,2)", "=SINH(1)",
        "=INDEX(TREND(B1:B6,A1:A6,A1:A6),3)"])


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
    # Post-2007 functions ride _xlfn. (verified: bare
    # they read #NAME? in LibreOffice); the classic
    # family rides bare and calculates there.
    for spelled in ("_xlfn.FORECAST.LINEAR(", "_xlfn.SEC(",
                    "_xlfn.COMBINA(", "_xlfn.ARABIC(",
                    "_xlfn.BASE(", "_xlfn.BITAND(",
                    "_xlfn.UNICHAR(", "_xlfn.COVARIANCE.S(",
                    "SLOPE(", "LINEST(", "ROMAN(", "SINH(",
                    "TREND("):
        assert spelled in text, spelled
    assert "_xlfn.SLOPE" not in text
    assert "_xlfn.ROMAN" not in text
    values = evaluate_workbook(import_xlsx(data))[0]
    _close_cell(values["K1"], 0.771428571428572)
    assert values["K2"] == 7.2
    assert values["K4"] == 1
    assert values["K6"] == 499
    assert values["K7"] == "00FF"
    assert values["K10"] == 2.7
    assert values["K11"] == "XDIX"


def test_ods_spelling_and_round_trip():
    from backend.spreadsheet import (
        evaluate_workbook,
        export_ods,
        import_ods,
    )
    data, _note = export_ods(_file_wb())
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        content = archive.read("content.xml").decode()
    # ODS spellings verified by LibreOffice conversion:
    # FORECAST.LINEAR / COVARIANCE.S under
    # COM.MICROSOFT.*, the rest native and bare.
    for spelled in ("COM.MICROSOFT.FORECAST.LINEAR(",
                    "COM.MICROSOFT.COVARIANCE.S(",
                    "SLOPE(", "SEC(", "COMBINA(", "ARABIC(",
                    "BASE(", "BITAND(", "UNICHAR(",
                    "ROMAN(", "SINH("):
        assert spelled in content, spelled
    assert "COM.MICROSOFT.SEC" not in content
    values = evaluate_workbook(import_ods(data))[0]
    _close_cell(values["K1"], 0.771428571428572)
    assert values["K2"] == 7.2
    assert values["K5"] == 20
    assert values["K9"] == "€"
    assert values["K10"] == 2.7


def test_defined_name_cannot_shadow_new_functions():
    from backend.spreadsheet import defined_name_from_spec
    for name in ("SLOPE", "TREND", "LINEST", "SINH",
                 "ROMAN", "BASE", "BITAND", "UNICHAR",
                 "COMBINA", "COVAR"):
        result = defined_name_from_spec(
            {"name": name, "ref": "Data!$A$1"},
            [], ["Data"])
        assert "entry" not in result, name
        assert "formula word" in result["error"], name


def test_existing_defined_name_keeps_its_meaning():
    from backend.spreadsheet import evaluate_workbook
    wb = _book(["=Slope(5)", "=Roman(5)"])
    wb["names"] = [
        {"name": "Slope", "ref": "LAMBDA(n,n+1000)"},
        {"name": "Roman", "ref": "LAMBDA(n,n+2000)"}]
    # As with the P36-P39 families, an existing defined
    # name keeps its meaning over the new function.
    values = evaluate_workbook(wb)[0]
    assert values["K1"] == 1005
    assert values["K2"] == 2005


# ------------------------------------------------------- JS mirror
def test_js_mirror_p40_family():
    script = """
import * as C from './mainfiles/frontend/js/features/create/spreadsheet_core.js';
const wb = JSON.parse(process.argv[1]);
const book = C.normalizeWorkbook(wb);
console.log(JSON.stringify(C.evaluateWorkbook(book)[0]));
"""
    formulas = [
        "=SLOPE(B1:B6,A1:A6)", "=INTERCEPT(B1:B6,A1:A6)",
        "=CORREL(B1:B6,A1:A6)", "=RSQ(B1:B6,A1:A6)",
        "=STEYX(B1:B6,A1:A6)", "=FORECAST(7,B1:B6,A1:A6)",
        "=FORECAST.LINEAR(7,B1:B6,A1:A6)",
        "=INDEX(TREND(B1:B6,A1:A6,A1:A6),3)",
        "=INDEX(GROWTH(B1:B6,A1:A6,A1:A6),2)",
        "=INDEX(LINEST(B1:B6,A1:A6,TRUE,TRUE),2,1)",
        "=INDEX(LINEST(B1:B6,A1:A6,TRUE,TRUE),4,1)",
        "=INDEX(LINEST(F1:F6,D1:E6),1,3)",
        "=INDEX(LOGEST(B1:B6,A1:A6),1,1)",
        "=SLOPE(I1:I4,H1:H4)", "=CORREL(A1:A3,B1:B2)",
        "=COVAR(B1:B6,A1:A6)", "=COVARIANCE.S(B1:B6,A1:A6)",
        "=STANDARDIZE(5,4.5,1.5)", "=FISHER(0.5)",
        "=SINH(1)", "=ACOSH(2)", "=SEC(0)", "=COT(1)",
        "=ACOT(-1)", "=COT(0)", "=SQRTPI(2)",
        "=FACTDOUBLE(7)", "=MULTINOMIAL(2,3,4)",
        "=SERIESSUM(2,1,2,A1:A3)", "=COMBINA(4,3)",
        "=PERMUTATIONA(4,3)", "=ROMAN(499,4)",
        "=ROMAN(999,1)", '=ARABIC("ID")', '=ARABIC("-LV")',
        "=BASE(255,16,4)", '=DECIMAL("FF",16)',
        "=BITAND(5,3)", "=BITLSHIFT(1,48)",
        "=UNICHAR(8364)", '=UNICODE("€")',
        "=LINEST(B1:B6,A1:A6,TRUE,TRUE)"]
    result = subprocess.run(
        ["node", "--input-type=module", "-e", script,
         json.dumps(_book(formulas))],
        check=False, cwd=_ROOT, capture_output=True,
        text=True, timeout=60)
    assert result.returncode == 0, result.stderr
    values = json.loads(result.stdout)
    expected = [
        0.771428571428572, 1.8, 0.87831006565368,
        0.771428571428572, 0.87831006565368, 7.2, 7.2,
        4.11428571428571, 3.16086117795442,
        0.20995626366713, 13.5, 2.0, 1.21132790309045, 10,
        "#N/A", 2.25, 2.7, 1 / 3, 0.549306144334055,
        1.1752011936438, 1.31695789692482, 1,
        0.642092615934331, 2.35619449019234, "#DIV/0!",
        2.506628274631, 105, 1260, 114, 20, 64, "ID",
        "LMVLIV", 499, -55, "00FF", 255, 1, "#NUM!",
        "€", 8364, 0.771428571428572]
    for i, want in enumerate(expected, 1):
        got = values[f"K{i}"]
        if isinstance(want, float):
            assert math.isclose(got, want, rel_tol=1e-12), \
                (i, got, want)
        else:
            assert got == want, (i, got, want)
    # The bare LINEST spills in the browser engine too.
    assert math.isclose(values["L42"], 1.8, rel_tol=1e-12)
