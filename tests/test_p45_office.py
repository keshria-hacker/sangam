"""P45-OFFICE: the engineering conversions recorded
in P44.

BIN2DEC/BIN2HEX/BIN2OCT, DEC2BIN/DEC2HEX/DEC2OCT,
HEX2BIN/HEX2DEC/HEX2OCT, OCT2BIN/OCT2DEC/OCT2HEX,
CONVERT, COMPLEX and the IM* complex family
(IMABS/IMAGINARY/IMREAL/IMARGUMENT/IMCONJUGATE/
IMEXP/IMLN/IMLOG10/IMLOG2/IMPOWER/IMPRODUCT/
IMDIV/IMSUB/IMSUM/IMSIN/IMCOS/IMTAN/IMSINH/
IMCOSH/IMSEC/IMCSC/IMCOT/IMSECH/IMCSCH/IMSQRT)
all read #NAME? before. Forty-one functions in
both engines (KNOWN_FUNCTIONS 413 -> 454);
IMQUOTIENT and IMCOTH, asked for by name, are not
Excel/LibreOffice functions and calculate in
Sangam only.

Expected values verified against LibreOffice
24.2.7.2 conversions both directions. Where Excel
and LibreOffice differ, Excel wins: invalid
digits, out-of-range values and bad places are
#NUM! (LibreOffice Err:502), an unknown or
incompatible CONVERT unit is #N/A (Err:502),
CONVERT factors are the exact definitions
(LibreOffice carries slightly stale constants
for a few units, and wrong ones for flb — the
foot-poundal — and MTON), and a complex
coefficient of 1 is omitted (LibreOffice writes
2+1i from IMSQRT/IMPOWER). Everything rides bare
in XLSX and ODS, the IMSINH/IMCOSH/IMTAN/IMCOT/
IMSEC/IMCSC/IMSECH/IMCSCH group included: bare
calculates in LibreOffice, _xlfn. reads #NAME?
there (verified).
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


# ------------------------------------------------ base conversions
def test_base_conversion_family():
    # All verified against LibreOffice.
    assert _value("=BIN2DEC(101)") == 5
    assert _value('=BIN2DEC("1111111111")') == -1
    assert _value('=BIN2DEC("0111111111")') == 511
    assert _value('=BIN2HEX("101",4)') == "0005"
    assert _value('=BIN2HEX("1111111111")') \
        == "FFFFFFFFFF"
    assert _value('=BIN2OCT("1111111111")') \
        == "7777777777"
    assert _value("=DEC2BIN(9)") == "1001"
    assert _value("=DEC2BIN(9,8)") == "00001001"
    assert _value("=DEC2BIN(-1)") == "1111111111"
    assert _value("=DEC2BIN(-512)") == "1000000000"
    assert _value("=DEC2HEX(255,4)") == "00FF"
    assert _value("=DEC2HEX(-1)") == "FFFFFFFFFF"
    assert _value("=DEC2OCT(8)") == "10"
    assert _value("=DEC2OCT(-1)") == "7777777777"
    assert _value('=HEX2DEC("FF")') == 255
    assert _value('=HEX2DEC("ff")') == 255
    assert _value('=HEX2DEC("FFFFFFFFFF")') == -1
    assert _value('=HEX2DEC("8000000000")') \
        == -549755813888
    assert _value('=HEX2BIN("B7",8)') == "10110111"
    assert _value('=HEX2BIN("FFFFFFFFFF")') \
        == "1111111111"
    assert _value('=HEX2OCT("FF")') == "377"
    assert _value('=OCT2DEC("7777777777")') == -1
    assert _value('=OCT2DEC("4000000000")') \
        == -536870912
    assert _value('=OCT2BIN("777")') == "111111111"
    assert _value('=OCT2BIN("7777777000")') \
        == "1000000000"
    assert _value('=OCT2HEX("777",4)') == "01FF"
    assert _value("=DEC2BIN(0,4)") == "0000"
    # Inputs read the verified way: numeric text and
    # TRUE count, decimals truncate for DEC2*, an
    # omitted places is simply absent.
    assert _value('=DEC2BIN("9")') == "1001"
    assert _value("=DEC2BIN(TRUE)") == "1"
    assert _value("=BIN2DEC(TRUE)") == 1
    assert _value("=DEC2BIN(9.9)") == "1001"
    assert _value("=DEC2BIN(-9.9)") == "1111110111"
    assert _value("=DEC2BIN(9,)") == "1001"
    assert _value('=DEC2BIN(9,"8")') == "00001001"
    assert _value('=BIN2DEC("")') == 0


def test_base_conversion_errors():
    # #NUM! is Excel's code (LibreOffice Err:502,
    # verified): bad digits, too many characters,
    # out of range, places outside 1..10 or too
    # small for the answer. Places is validated
    # even when a negative answer ignores it.
    for formula in (
            '=BIN2DEC("102")', '=BIN2DEC("11111111111")',
            '=BIN2DEC("00000000001")', "=BIN2DEC(101.9)",
            "=BIN2DEC(-101)", '=BIN2DEC(" 101")',
            '=BIN2HEX("101",0)', '=BIN2HEX("101",11)',
            '=BIN2HEX("1111111111",0)',
            "=DEC2BIN(512)", "=DEC2BIN(-513)",
            "=DEC2BIN(9,3)", "=DEC2BIN(9,0)",
            "=DEC2BIN(9,11)", "=DEC2BIN(-1,20)",
            "=DEC2BIN(9,TRUE)",
            "=DEC2HEX(549755813888)",
            "=DEC2HEX(-549755813889)",
            "=DEC2OCT(536870912)",
            '=HEX2DEC("XYZ")', '=HEX2DEC("FFFFFFFFFFF")',
            '=HEX2BIN("200")', '=HEX2BIN("3FF")',
            '=HEX2BIN("8000000000")',
            '=HEX2OCT("3FFFFFFF")',
            '=OCT2DEC("8")', '=OCT2BIN("1000")',
            '=OCT2BIN("7777776777")'):
        assert _value(formula) == "#NUM!", formula
    # Non-numeric DEC input and wrong arity are
    # #VALUE!.
    assert _value('=DEC2BIN("abc")') == "#VALUE!"
    assert _value("=BIN2DEC()") == "#VALUE!"
    assert _value("=BIN2DEC(101,2)") == "#VALUE!"


# --------------------------------------------------------- CONVERT
def test_convert_family():
    _close('=CONVERT(1,"km","m")', 1000)
    _close('=CONVERT(1,"mi","km")', 1.609344)
    # Exact definitions (Excel); LibreOffice's lbm
    # constant is slightly stale (verified).
    _close('=CONVERT(1,"lbm","kg")', 0.45359237)
    _close('=CONVERT(68,"F","C")', 20)
    _close('=CONVERT(0,"C","K")', 273.15)
    _close('=CONVERT(-40,"C","F")', -40)
    _close('=CONVERT(100,"C","Reau")', 80)
    _close('=CONVERT(491.67,"Rank","F")', 32)
    # A prefixed kelvin scales (verified).
    _close('=CONVERT(1,"kK","C")', 726.85)
    _close('=CONVERT(6,"gal","l")', 22.712470704)
    _close('=CONVERT(6,"tsp","tbs")', 2)
    _close('=CONVERT(1,"kWh","J")', 3600000)
    _close('=CONVERT(256,"Gibit","Mibyte")', 32768)
    _close('=CONVERT(1,"Mbyte","bit")', 8000000)
    # Prefixes square and cube with area/volume
    # units (verified).
    _close('=CONVERT(1,"km2","m2")', 1000000)
    _close('=CONVERT(1,"km3","l")', 1e12)
    _close('=CONVERT(1,"cm2","m2")', 0.0001)
    _close('=CONVERT(1,"mph","m/s")', 0.44704)
    _close('=CONVERT(1,"kn","m/s")', 1852 / 3600)
    _close('=CONVERT(1,"yr","day")', 365.25)
    _close('=CONVERT(1,"ms","sec")', 0.001)
    _close('=CONVERT(1,"atm","Pa")', 101325)
    _close('=CONVERT(1,"kPa","Pa")', 1000)
    # Exact foot-pound; LibreOffice answers the
    # foot-poundal (verified — Excel wins).
    _close('=CONVERT(1,"flb","J")', 1.3558179483314003)
    _close('=CONVERT(1,"MTON","ft3")', 40)
    _close('=CONVERT(1,"acre","ha")', 0.40468564224)
    _close('=CONVERT(1,"pond","N")', 0.00980665)
    _close('=CONVERT(1,"daL","l")', 10)
    _close('=CONVERT(1,"eL","l")', 10)
    _close('=CONVERT(TRUE,"m","ft")', 1 / 0.3048)


def test_convert_errors():
    # Unknown or incompatible units are #N/A
    # (Excel; LibreOffice Err:502, verified),
    # including a prefix on a unit that refuses one
    # and a binary prefix outside information.
    for formula in (
            '=CONVERT(1,"nope","m")',
            '=CONVERT(1,"m","nope")',
            '=CONVERT(1,"m","sec")',
            '=CONVERT(1,"kmi","m")',
            '=CONVERT(1,"kC","F")',
            '=CONVERT(1,"Kim","m")',
            '=CONVERT(1,"kha","m2")',
            '=CONVERT(1," m","ft")',
            '=CONVERT(1,2,"ft")'):
        assert _value(formula) == "#N/A", formula
    assert _value('=CONVERT("x","m","ft")') == "#VALUE!"


# --------------------------------------------------------- COMPLEX
def test_complex_family():
    assert _value("=COMPLEX(3,4)") == "3+4i"
    assert _value("=COMPLEX(3,-4)") == "3-4i"
    assert _value("=COMPLEX(0,4)") == "4i"
    assert _value("=COMPLEX(0,-1)") == "-i"
    assert _value("=COMPLEX(1,1)") == "1+i"
    assert _value("=COMPLEX(3,0)") == "3"
    assert _value("=COMPLEX(0,0)") == "0"
    assert _value('=COMPLEX(3,4,"j")') == "3+4j"
    assert _value("=COMPLEX(1.5,2.25)") == "1.5+2.25i"
    # 15 significant digits, scientific outside
    # 1e-4..1e15 (verified).
    assert _value("=COMPLEX(1e20,1)") == "1e+20+i"
    assert _value("=COMPLEX(0.00001,1)") == "1e-05+i"
    assert _value("=COMPLEX(0.0001,1)") == "0.0001+i"
    assert _value("=COMPLEX(1/3,2/3)") \
        == "0.333333333333333+0.666666666666667i"
    assert _value('=COMPLEX(3,4,"x")') == "#VALUE!"
    assert _value('=COMPLEX(3,4,"I")') == "#VALUE!"
    assert _value("=COMPLEX(3)") == "#VALUE!"


def test_im_family():
    assert _value('=IMABS("3+4i")') == 5
    assert _value("=IMABS(-5)") == 5
    assert _value('=IMREAL("3+4j")') == 3
    assert _value('=IMAGINARY("3+4i")') == 4
    assert _value("=IMREAL(TRUE)") == 1
    _close('=IMARGUMENT("1+i")', math.pi / 4)
    _close('=IMARGUMENT("-1")', math.pi)
    assert _value('=IMCONJUGATE("3+4j")') == "3-4j"
    assert _value('=IMSUM("3+4i","1-i")') == "4+3i"
    # The first suffix wins (verified).
    assert _value('=IMSUM("3+4j","1-i")') == "4+3j"
    assert _value("=IMSUM(1,2,3)") == "6"
    assert _value('=IMSUB("3+4i","1+i")') == "2+3i"
    assert _value('=IMPRODUCT("3+4i","1+i")') == "-1+7i"
    assert _value('=IMDIV("4+2i","1+i")') == "3-i"
    # IMQUOTIENT/IMCOTH calculate in Sangam only
    # (#NAME? in Excel/LibreOffice, verified).
    assert _value('=IMQUOTIENT("4+2i","1+i")') == "3-i"
    assert _value('=IMCOTH("1+i")') \
        == "0.868014142895925-0.217621561854403i"
    assert _value('=IMPOWER("2+3i",2)') == "-5+12i"
    assert _value('=IMPOWER("4",0.5)') == "2"
    assert _value('=IMEXP(0)') == "1"
    assert _value('=IMEXP("1+i")') \
        == "1.46869393991589+2.28735528717884i"
    assert _value('=IMLN("1+i")') \
        == "0.346573590279973+0.785398163397448i"
    assert _value('=IMLOG10("100")') == "2"
    assert _value('=IMLOG2("8")') == "3"
    # A coefficient of 1 is omitted (Excel;
    # LibreOffice writes 2+1i here, verified).
    assert _value('=IMSQRT("3+4i")') == "2+i"
    assert _value('=IMSQRT("-4")') == "2i"
    assert _value('=IMSIN("1+i")') \
        == "1.29845758141598+0.634963914784736i"
    assert _value('=IMCOS("1+i")') \
        == "0.833730025131149-0.988897705762865i"
    assert _value('=IMTAN("1+i")') \
        == "0.271752585319512+1.08392332733869i"
    assert _value('=IMSINH("1+i")') \
        == "0.634963914784736+1.29845758141598i"
    assert _value('=IMCOSH("1+i")') \
        == "0.833730025131149+0.988897705762865i"
    assert _value('=IMSEC("1+i")') \
        == "0.498337030555187+0.591083841721045i"
    assert _value('=IMCOT("1+i")') \
        == "0.217621561854403-0.868014142895925i"
    assert _value('=IMSECH("1+i")') \
        == "0.498337030555187-0.591083841721045i"
    # Scientific notation parses in both parts.
    assert _value('=IMREAL("1E+2+3E-1i")') == 100
    _close('=IMAGINARY("1E+2+3E-1i")', 0.3)


def test_im_errors():
    # #NUM! is Excel's code (LibreOffice Err:502,
    # verified): unparsable text, division by zero,
    # log/argument of zero, overflow.
    for formula in (
            '=IMABS("abc")', '=IMABS("")',
            '=IMREAL("3 + 4i")', '=IMREAL("3+4")',
            '=IMREAL("4i+3")', '=IMARGUMENT("0")',
            '=IMDIV("1+i","0")', '=IMPOWER("0",0)',
            '=IMPOWER("0",-1)', '=IMEXP(1000)',
            '=IMLN(0)', '=IMCOT("0")', '=IMCSC("0")'):
        assert _value(formula) == "#NUM!", formula
    assert _value("=IMSUM()") == "#VALUE!"


# ------------------------------------------------- file spelling
def _file_wb():
    return _book([
        '=BIN2DEC("1111111111")',
        '=DEC2BIN(9,8)',
        '=HEX2DEC("FF")',
        '=CONVERT(68,"F","C")',
        "=COMPLEX(3,4)",
        '=IMSUM("3+4i","1-i")',
        '=IMSINH("1+i")',
        '=IMTAN("1+i")'])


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
    # Everything rides bare in XLSX (verified:
    # LibreOffice calculates the bare spellings,
    # _xlfn. reads #NAME? there).
    for spelled in ("BIN2DEC(", "DEC2BIN(", "HEX2DEC(",
                    "CONVERT(", "COMPLEX(", "IMSUM(",
                    "IMSINH(", "IMTAN("):
        assert spelled in text, spelled
    assert "_xlfn.BIN2DEC" not in text
    assert "_xlfn.IMSINH" not in text
    values = evaluate_workbook(import_xlsx(data))[0]
    assert values["K1"] == -1
    assert values["K2"] == "00001001"
    assert values["K3"] == 255
    assert values["K4"] == 20
    assert values["K5"] == "3+4i"
    assert values["K6"] == "4+3i"


def test_ods_spelling_and_round_trip():
    from backend.spreadsheet import (
        evaluate_workbook,
        export_ods,
        import_ods,
    )
    data, _note = export_ods(_file_wb())
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        content = archive.read("content.xml").decode()
    # Everything rides bare in ODS too (verified by
    # LibreOffice conversion both ways).
    for spelled in ("BIN2DEC(", "DEC2BIN(", "HEX2DEC(",
                    "CONVERT(", "COMPLEX(", "IMSUM(",
                    "IMSINH(", "IMTAN("):
        assert spelled in content, spelled
    assert "COM.MICROSOFT.BIN2DEC" not in content
    assert "COM.MICROSOFT.IMSINH" not in content
    values = evaluate_workbook(import_ods(data))[0]
    assert values["K1"] == -1
    assert values["K3"] == 255
    assert values["K5"] == "3+4i"
    assert values["K6"] == "4+3i"


def test_defined_name_cannot_shadow_new_functions():
    from backend.spreadsheet import defined_name_from_spec
    for name in ("BIN2DEC", "CONVERT", "COMPLEX",
                 "IMSUM", "IMSINH", "IMQUOTIENT"):
        result = defined_name_from_spec(
            {"name": name, "ref": "Data!$A$1"},
            [], ["Data"])
        assert "entry" not in result, name
        assert "formula word" in result["error"], name


def test_existing_defined_name_keeps_its_meaning():
    from backend.spreadsheet import evaluate_workbook
    wb = _book(["=Convert(5)", "=Imsum(5)"])
    wb["names"] = [
        {"name": "Convert", "ref": "LAMBDA(n,n+1000)"},
        {"name": "Imsum", "ref": "LAMBDA(n,n+2000)"}]
    values = evaluate_workbook(wb)[0]
    assert values["K1"] == 1005
    assert values["K2"] == 2005


# ------------------------------------------------------- JS mirror
def test_js_mirror_p45_family():
    script = """
import * as C from './mainfiles/frontend/js/features/create/spreadsheet_core.js';
const wb = JSON.parse(process.argv[1]);
const book = C.normalizeWorkbook(wb);
console.log(JSON.stringify(C.evaluateWorkbook(book)[0]));
"""
    formulas = [
        '=BIN2DEC("1111111111")',
        '=BIN2HEX("101",4)',
        "=DEC2BIN(-1)",
        "=DEC2HEX(255,4)",
        '=HEX2DEC("FFFFFFFFFF")',
        '=HEX2BIN("200")',
        '=OCT2HEX("777",4)',
        '=CONVERT(1,"lbm","kg")',
        '=CONVERT(68,"F","C")',
        '=CONVERT(256,"Gibit","Mibyte")',
        '=CONVERT(1,"km2","m2")',
        '=CONVERT(1,"nope","m")',
        "=COMPLEX(1/3,2/3)",
        '=IMABS("3+4i")',
        '=IMSUM("3+4j","1-i")',
        '=IMDIV("4+2i","1+i")',
        '=IMQUOTIENT("4+2i","1+i")',
        '=IMPOWER("i",2)',
        '=IMEXP("1+i")',
        '=IMSQRT("3+4i")',
        '=IMSINH("1+i")',
        '=IMCOTH("1+i")',
        '=IMABS("abc")']
    wb = _book(formulas)
    result = subprocess.run(
        ["node", "--input-type=module", "-e", script,
         json.dumps(wb)],
        check=False, cwd=_ROOT, capture_output=True,
        text=True, timeout=60)
    assert result.returncode == 0, result.stderr
    values = json.loads(result.stdout)
    expected = [
        -1, "0005", "1111111111", "00FF", -1, "#NUM!",
        "01FF", 0.45359237, 20.0, 32768.0, 1000000.0,
        "#N/A", "0.333333333333333+0.666666666666667i",
        5.0, "4+3j", "3-i", "3-i",
        "-1+1.22464679914735e-16i",
        "1.46869393991589+2.28735528717884i", "2+i",
        "0.634963914784736+1.29845758141598i",
        "0.868014142895925-0.217621561854403i",
        "#NUM!"]
    for i, want in enumerate(expected, 1):
        got = values[f"K{i}"]
        if isinstance(want, float):
            assert math.isclose(got, want, rel_tol=1e-12), \
                (i, got, want)
        else:
            assert got == want, (i, got, want)
