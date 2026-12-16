"""P36-OFFICE: the everyday formula family evaluates.

An ordinary Excel/LibreOffice sheet uses PRODUCT, STDEV,
ROUNDUP, CEILING, WORKDAY, XMATCH and friends daily; every
one of them read #NAME? in Sangam until now (both engines).
This batch evaluates the whole family in the Python and JS
engines with identical semantics, spells the newer names
the way Excel stores them (``_xlfn.`` in XLSX, verified
against LibreOffice 24.2.7.2: XOR/ISOWEEKNUM/DAYS then
calculate there, XMATCH/TEXTBEFORE/CHOOSECOLS/WRAPROWS are
preserved and named in the ODS export note), and spells
CEILING/FLOOR as ``COM.MICROSOFT.*`` in ODS, which is
LibreOffice's own spelling for Excel's legacy pair.

Where Excel and LibreOffice differ, Excel wins: MODE with
no repeat is #N/A (LibreOffice: #VALUE!), TYPE(TRUE) is 4
(LibreOffice: 1), DATEDIF "MD" never goes negative
(LibreOffice answers -1 for 31 Jan to 1 Mar, verified).
"""
from __future__ import annotations

import io
import json
import math
import os
import subprocess
import sys
import zipfile
from datetime import date
from pathlib import Path

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _cells():
    return {"B1": {"v": "1"}, "B2": {"v": "2"},
            "B3": {"v": "3"}, "B4": {"v": "4"},
            "C1": {"v": "10"}, "C2": {"v": "20"},
            "C3": {"v": "30"}, "C4": {"v": "40"},
            "D1": {"v": "apple"}, "D2": {"v": "Banana"},
            "A10": {"v": "1"}, "B10": {"v": "2"},
            "A11": {"v": "3"}, "B11": {"v": "4"}}


def _value(formula):
    from backend.spreadsheet import evaluate_workbook
    data = _cells()
    data["E1"] = {"v": formula}
    wb = {"sangam_sheet": 1, "sheets": [
        {"name": "Data", "cells": data}]}
    return evaluate_workbook(wb)[0].get("E1")


def _close(formula, expected):
    result = _value(formula)
    assert isinstance(result, (int, float)) \
        and not isinstance(result, bool), (formula, result)
    assert math.isclose(result, expected, rel_tol=1e-12), \
        (formula, result, expected)


# ------------------------------------------------------- math
def test_rounding_and_sign_family():
    assert _value("=ROUNDUP(1.21,1)") == 1.3
    assert _value("=ROUNDUP(-1.21,1)") == -1.3
    assert _value("=ROUNDUP(1234,-2)") == 1300
    assert _value("=ROUNDDOWN(1.29,1)") == 1.2
    assert _value("=TRUNC(-1.99)") == -1
    assert _value("=TRUNC(1.234,2)") == 1.23
    assert _value("=SIGN(-5)") == -1
    assert _value("=SIGN(0)") == 0
    assert _value("=QUOTIENT(-7,2)") == -3
    assert _value("=QUOTIENT(7,0)") == "#DIV/0!"
    assert _value("=EVEN(1.5)") == 2
    assert _value("=EVEN(-1.5)") == -2
    assert _value("=EVEN(0)") == 0
    assert _value("=ODD(2)") == 3
    assert _value("=ODD(0)") == 1


def test_ceiling_floor_mround_legacy_signs():
    # LibreOffice-verified: CEILING(-4.2,-1) is -5 and
    # FLOOR(-4.8,-1) is -4 (the legacy pair rounds away
    # from / toward zero), mixed signs refuse.
    assert _value("=CEILING(4.2,1)") == 5
    assert _value("=CEILING(-4.2,-1)") == -5
    assert _value("=FLOOR(4.8,1)") == 4
    assert _value("=FLOOR(-4.8,-1)") == -4
    assert _value("=CEILING(4.2,-1)") == "#NUM!"
    assert _value("=CEILING(4.2,0)") == 0
    assert _value("=MROUND(10,3)") == 9
    assert _value("=MROUND(-10,-3)") == -9
    assert _value("=MROUND(10,0)") == "#DIV/0!"
    assert _value("=MROUND(10,-3)") == "#NUM!"


def test_exp_log_trig_and_pi():
    _close("=EXP(1)", math.e)
    assert _value("=EXP(1000)") == "#VALUE!"
    _close("=LN(2.718281828459045)", 1)
    assert _value("=LN(0)") == "#NUM!"
    assert _value("=LOG(100)") == 2
    assert _value("=LOG(8,2)") == 3
    assert _value("=LOG(10,1)") == "#NUM!"
    assert _value("=LOG10(1000)") == 3
    _close("=PI()", math.pi)
    assert _value("=PI(1)") == "#VALUE!"
    _close("=SIN(PI()/2)", 1)
    assert _value("=COS(0)") == 1
    assert _value("=TAN(0)") == 0
    _close("=ASIN(1)", math.pi / 2)
    assert _value("=ASIN(2)") == "#NUM!"
    assert _value("=ACOS(1)") == 0
    _close("=ATAN(1)", math.pi / 4)
    # Excel ATAN2(x, y) is the angle to the point (x, y).
    _close("=ATAN2(0,1)", math.pi / 2)
    assert _value("=ATAN2(1,0)") == 0
    _close("=DEGREES(PI())", 180)
    _close("=RADIANS(180)", math.pi)


def test_gcd_lcm_fact_combin_permut():
    assert _value("=GCD(12,18,30)") == 6
    assert _value("=GCD(0,0)") == 0
    assert _value("=GCD(-1,2)") == "#NUM!"
    assert _value("=LCM(4,6)") == 12
    assert _value("=LCM(4,0)") == 0
    assert _value("=FACT(5)") == 120
    assert _value("=FACT(0)") == 1
    assert _value("=FACT(-1)") == "#NUM!"
    assert _value("=FACT(171)") == "#VALUE!"
    assert _value("=COMBIN(5,2)") == 10
    assert _value("=COMBIN(5,6)") == "#NUM!"
    assert _value("=PERMUT(5,2)") == 20


# ------------------------------------------------------- stats
def test_product_sumsq_spread_statistics():
    assert _value("=PRODUCT(B1:B4)") == 24
    assert _value("=PRODUCT(D1:D2)") == 0
    assert _value("=SUMSQ(B1:B4)") == 30
    _close("=STDEV(B1:B4)", 1.2909944487358056)
    _close("=STDEVP(B1:B4)", 1.118033988749895)
    _close("=VAR(B1:B4)", 5 / 3)
    _close("=VARP(B1:B4)", 1.25)
    assert _value("=STDEV(B1)") == "#DIV/0!"
    assert _value("=STDEVP(B1)") == 0
    _close("=GEOMEAN(B1:B4)", 2.2133638394006434)
    _close("=HARMEAN(B1:B4)", 1.92)
    assert _value("=GEOMEAN(B1:B4,-1)") == "#NUM!"


def test_percentile_quartile_rank_mode():
    assert _value("=PERCENTILE(B1:B4,0.25)") == 1.75
    assert _value("=PERCENTILE(B1:B4,0)") == 1
    assert _value("=PERCENTILE(B1:B4,1)") == 4
    assert _value("=PERCENTILE(B1:B4,1.5)") == "#NUM!"
    assert _value("=QUARTILE(B1:B4,1)") == 1.75
    assert _value("=QUARTILE(B1:B4,3)") == 3.25
    assert _value("=QUARTILE(B1:B4,0)") == 1
    assert _value("=QUARTILE(B1:B4,5)") == "#NUM!"
    assert _value("=RANK(3,B1:B4)") == 2
    assert _value("=RANK(3,B1:B4,1)") == 3
    assert _value("=MODE(B1:B4,B2)") == 2
    # Excel answers #N/A when nothing repeats.
    assert _value("=MODE(B1:B4)") == "#N/A"


# ------------------------------------------------------- logic/info/text
def test_xor_and_info_family():
    assert _value("=XOR(TRUE,FALSE)") is True
    assert _value("=XOR(TRUE,FALSE,TRUE)") is False
    assert _value("=ISEVEN(2.5)") is True
    assert _value("=ISODD(-3)") is True
    assert _value("=ISLOGICAL(TRUE)") is True
    assert _value("=ISLOGICAL(B1)") is False
    assert _value("=ISNONTEXT(B1)") is True
    assert _value("=ISNONTEXT(D1)") is False
    assert _value("=TYPE(B1)") == 1
    assert _value("=TYPE(D1)") == 2
    # Excel TYPE(TRUE) is 4 (LibreOffice says 1).
    assert _value("=TYPE(TRUE)") == 4
    assert _value("=TYPE(1/0)") == 16
    assert _value("=TYPE(B1:B2)") == 64
    assert _value("=N(TRUE)") == 1
    assert _value("=N(D1)") == 0
    assert _value("=N(DATE(2024,1,1))") == 45292
    assert _value("=T(D1)") == "apple"
    assert _value("=T(B1)") == ""


def test_char_code_clean():
    assert _value("=CHAR(65)") == "A"
    assert _value("=CHAR(0)") == "#VALUE!"
    assert _value("=CHAR(256)") == "#VALUE!"
    assert _value('=CODE("AB")') == 65
    assert _value('=CODE("")') == "#VALUE!"
    assert _value('=CLEAN(CHAR(7)&"a"&CHAR(31)&"b")') == "ab"


def test_textbefore_textafter():
    assert _value('=TEXTBEFORE("a-b-c","-")') == "a"
    assert _value('=TEXTBEFORE("a-b-c","-",2)') == "a-b"
    assert _value('=TEXTBEFORE("a-b-c","-",-1)') == "a-b"
    assert _value('=TEXTAFTER("a-b-c","-")') == "b-c"
    assert _value('=TEXTAFTER("a-b-c","-",-1)') == "c"
    assert _value('=TEXTBEFORE("abc","x")') == "#N/A"
    assert _value(
        '=TEXTBEFORE("abc","x",1,0,0,"none")') == "none"
    assert _value('=TEXTAFTER("abc","x",1,0,1)') == ""
    assert _value('=TEXTBEFORE("aBc","b",1,1)') == "a"
    assert _value('=TEXTBEFORE("abc","-",0)') == "#VALUE!"


# ------------------------------------------------------- dates
def test_clock_parts_and_timevalue():
    assert _value("=HOUR(TIME(13,30,15))") == 13
    assert _value("=MINUTE(TIME(13,30,15))") == 30
    assert _value("=SECOND(TIME(13,30,15))") == 15
    assert _value("=HOUR(0.5)") == 12
    assert _value("=HOUR(-0.5)") == "#NUM!"
    assert _value('=TIMEVALUE("13:30")') == 0.5625
    assert _value('=TIMEVALUE("1:30 PM")') == 0.5625
    assert _value('=TIMEVALUE("12:00 AM")') == 0
    assert _value('=TIMEVALUE("noon")') == "#VALUE!"


def test_datedif_days_weeknum():
    start = "DATE(2020,1,15)"
    end = "DATE(2024,3,20)"
    assert _value(f'=DATEDIF({start},{end},"Y")') == 4
    assert _value(f'=DATEDIF({start},{end},"M")') == 50
    assert _value(f'=DATEDIF({start},{end},"D")') == 1526
    assert _value(f'=DATEDIF({start},{end},"YM")') == 2
    assert _value(f'=DATEDIF({start},{end},"YD")') == 65
    assert _value(f'=DATEDIF({start},{end},"MD")') == 5
    assert _value(f'=DATEDIF({end},{start},"Y")') == "#NUM!"
    assert _value(f'=DATEDIF({start},{end},"Q")') == "#NUM!"
    # Leap-day anniversary: not yet a year on 28 Feb.
    assert _value(
        '=DATEDIF(DATE(2020,2,29),DATE(2021,2,28),"Y")') == 0
    # "MD" never goes negative (LibreOffice answers -1).
    assert _value(
        '=DATEDIF(DATE(2024,1,31),DATE(2024,3,1),"MD")') == 1
    assert _value(
        "=DAYS(DATE(2024,1,10),DATE(2024,1,1))") == 9
    assert _value("=WEEKNUM(DATE(2024,1,1))") == 1
    assert _value("=WEEKNUM(DATE(2023,1,1),2)") == 1
    assert _value("=WEEKNUM(DATE(2023,12,31),21)") == 52
    assert _value("=WEEKNUM(DATE(2024,1,1),9)") == "#NUM!"
    assert _value("=ISOWEEKNUM(DATE(2023,1,1))") == 52
    assert _value("=ISOWEEKNUM(DATE(2024,1,1))") == 1


def test_networkdays_workday():
    assert _value(
        "=NETWORKDAYS(DATE(2024,1,1),DATE(2024,1,7))") == 5
    assert _value(
        "=NETWORKDAYS(DATE(2024,1,7),DATE(2024,1,1))") == -5
    # January 2024 has 23 weekdays; New Year's Day off: 22.
    assert _value(
        "=NETWORKDAYS(DATE(2024,1,1),DATE(2024,1,31),"
        "DATE(2024,1,1))") == 22
    assert _value("=WORKDAY(DATE(2024,1,5),1)") \
        == date(2024, 1, 8)
    assert _value("=WORKDAY(DATE(2024,1,8),-1)") \
        == date(2024, 1, 5)
    assert _value(
        "=WORKDAY(DATE(2024,1,5),1,DATE(2024,1,8))") \
        == date(2024, 1, 9)


# ------------------------------------------------------- lookup/shape
def test_xmatch_lookup():
    assert _value("=XMATCH(3,B1:B4)") == 3
    assert _value("=XMATCH(5,B1:B4)") == "#N/A"
    assert _value("=XMATCH(2.5,B1:B4,-1)") == 2
    assert _value("=XMATCH(2.5,B1:B4,1)") == 3
    assert _value('=XMATCH("b*",D1:D2,2)') == 2
    assert _value("=XMATCH(2,B1:B4,0,-1)") == 2
    assert _value("=LOOKUP(3,B1:B4,C1:C4)") == 30
    assert _value("=LOOKUP(2.5,B1:B4,C1:C4)") == 20
    assert _value("=LOOKUP(0,B1:B4,C1:C4)") == "#N/A"
    assert _value("=LOOKUP(3,B1:C4)") == 30


def test_choose_and_wrap_shapes():
    assert _value("=SUM(CHOOSECOLS(A10:B11,2))") == 6
    assert _value("=SUM(CHOOSEROWS(A10:B11,-1))") == 7
    assert _value("=SUM(CHOOSECOLS(A10:B11,1,2))") == 10
    assert _value("=CHOOSECOLS(A10:B11,3)") == "#VALUE!"
    assert _value("=SUM(WRAPROWS(B1:B4,3))") == 10
    assert _value("=SUM(WRAPCOLS(B1:B4,3))") == 10
    # The pad cell is #N/A unless the caller names one.
    assert _value("=INDEX(WRAPROWS(B1:B4,3),2,3)") == "#N/A"
    assert _value("=INDEX(WRAPROWS(B1:B4,3,0),2,3)") == 0
    assert _value("=INDEX(WRAPCOLS(B1:B4,3,0),3,2)") == 0
    assert _value("=WRAPROWS(B1:B4,0)") == "#VALUE!"


# ------------------------------------------------------- files
def _wb():
    cells = _cells()
    formulas = [
        "=PRODUCT(B1:B4)", "=STDEV(B1:B4)",
        "=CEILING(-4.2,-1)", "=FLOOR(-4.8,-1)",
        "=XOR(TRUE,FALSE)",
        "=ISOWEEKNUM(DATE(2023,1,1))",
        "=DAYS(DATE(2024,1,10),DATE(2024,1,1))",
        "=XMATCH(3,B1:B4)", '=TEXTBEFORE("a-b","-")',
        "=SUM(CHOOSECOLS(A10:B11,2))",
        "=SUM(WRAPROWS(B1:B4,3))",
        "=WORKDAY(DATE(2024,1,5),1)"]
    for i, formula in enumerate(formulas, 1):
        cells[f"E{i}"] = {"v": formula}
    return {"sangam_sheet": 1, "sheets": [
        {"name": "Data", "cells": cells}]}


def test_xlsx_spelling_and_round_trip():
    from backend.spreadsheet import (
        evaluate_workbook,
        export_xlsx,
        import_xlsx,
    )
    data = export_xlsx(_wb())
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        sheet = next(
            name for name in archive.namelist()
            if name.startswith("xl/worksheets"))
        text = archive.read(sheet).decode()
    # Newer names ride Excel's _xlfn. spelling (bare, they
    # read #NAME? in LibreOffice — verified); the everyday
    # classics stay bare.
    for spelled in ("_xlfn.XOR(", "_xlfn.ISOWEEKNUM(",
                    "_xlfn.DAYS(", "_xlfn.XMATCH(",
                    "_xlfn.TEXTBEFORE(",
                    "_xlfn.CHOOSECOLS(",
                    "_xlfn.WRAPROWS(", "PRODUCT(",
                    "CEILING("):
        assert spelled in text, spelled
    back = import_xlsx(data)
    values = evaluate_workbook(back)[0]
    assert values["E1"] == 24
    assert values["E3"] == -5
    assert values["E5"] is True
    assert values["E6"] == 52
    assert values["E8"] == 3
    assert values["E9"] == "a"
    assert values["E10"] == 6
    assert values["E12"] == date(2024, 1, 8)


def test_ods_spelling_note_and_round_trip():
    from backend.spreadsheet import (
        evaluate_workbook,
        export_notes,
        export_ods,
        import_ods,
    )
    wb = _wb()
    data, _note = export_ods(wb)
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        content = archive.read("content.xml").decode()
    # LibreOffice's own spellings, verified both ways:
    # COM.MICROSOFT. for the legacy CEILING/FLOOR pair,
    # bare XOR/ISOWEEKNUM/DAYS (it calculates those), and
    # _xlfn. preserved for the ones it cannot calculate.
    for spelled in ("COM.MICROSOFT.CEILING(",
                    "COM.MICROSOFT.FLOOR(", "of:=XOR(",
                    "ISOWEEKNUM(", "DAYS(",
                    "_xlfn.XMATCH(", "_xlfn.TEXTBEFORE(",
                    "_xlfn.CHOOSECOLS(", "_xlfn.WRAPROWS("):
        assert spelled in content, spelled
    notes = export_notes(wb, "ods")
    assert any("XMATCH" in note and "TEXTBEFORE" in note
               and "#NAME?" in note for note in notes), notes
    back = import_ods(data)
    values = evaluate_workbook(back)[0]
    assert values["E1"] == 24
    assert values["E3"] == -5
    assert values["E5"] is True
    assert values["E8"] == 3
    assert values["E9"] == "a"
    assert values["E12"] == date(2024, 1, 8)


def test_defined_name_cannot_shadow_everyday_function():
    from backend.spreadsheet import defined_name_from_spec
    result = defined_name_from_spec(
        {"name": "PRODUCT", "ref": "Data!$B$1"},
        [], ["Data"])
    assert "entry" not in result
    assert "formula word" in result["error"]


# ------------------------------------------------------- JS mirror
def test_js_mirror_everyday_family():
    script = """
import * as C from './mainfiles/frontend/js/features/create/spreadsheet_core.js';
const wb = JSON.parse(process.argv[1]);
const book = C.normalizeWorkbook(wb);
console.log(JSON.stringify(C.evaluateWorkbook(book)[0]));
"""
    formulas = [
        "=PRODUCT(B1:B4)", "=STDEV(B1:B4)",
        "=PERCENTILE(B1:B4,0.25)", "=MODE(B1:B4)",
        "=ROUNDUP(-1.21,1)", "=CEILING(-4.2,-1)",
        "=MROUND(10,3)", "=GCD(12,18)", "=COMBIN(5,2)",
        "=XOR(TRUE,FALSE,TRUE)", "=TYPE(TRUE)",
        "=TYPE(1/0)", '=TEXTAFTER("a-b-c","-",-1)',
        "=HOUR(TIME(13,30,15))",
        '=DATEDIF(DATE(2020,1,15),DATE(2024,3,20),"MD")',
        "=NETWORKDAYS(DATE(2024,1,1),DATE(2024,1,7))",
        "=WORKDAY(DATE(2024,1,5),1)",
        "=ISOWEEKNUM(DATE(2023,1,1))",
        "=XMATCH(2.5,B1:B4,-1)", "=LOOKUP(2.5,B1:B4,C1:C4)",
        "=SUM(CHOOSECOLS(A10:B11,2))",
        "=INDEX(WRAPROWS(B1:B4,3),2,3)",
        "=ATAN2(0,1)", "=CHAR(65)", "=EVEN(-1.5)"]
    cells = _cells()
    for i, formula in enumerate(formulas, 1):
        cells[f"E{i}"] = {"v": formula}
    wb = {"sangam_sheet": 1, "sheets": [
        {"name": "Data", "cells": cells}]}
    result = subprocess.run(
        ["node", "--input-type=module", "-e", script,
         json.dumps(wb)],
        check=False, cwd=_ROOT, capture_output=True,
        text=True, timeout=60)
    assert result.returncode == 0, result.stderr
    values = json.loads(result.stdout)
    expected = [
        24, 1.2909944487358056, 1.75, "#N/A", -1.3, -5, 9,
        6, 10, False, 4, 16, "c", 13, 5, 5,
        "2024-01-08T00:00:00.000Z", 52, 2, 20, 6, "#N/A",
        1.5707963267948966, "A", -2]
    for i, want in enumerate(expected, 1):
        got = values[f"E{i}"]
        if isinstance(want, float):
            assert math.isclose(got, want, rel_tol=1e-12), \
                (i, got, want)
        else:
            assert got == want, (i, got, want)


def test_existing_defined_name_keeps_its_meaning():
    # A workbook carrying Fact the recursive LAMBDA (the
    # P34 shape) must not change meaning now that FACT the
    # function exists; a workbook without the name gets
    # the function. LET variables shadow the same way.
    from backend.spreadsheet import evaluate_workbook
    cells = _cells()
    cells["E1"] = {"v": "=Fact(5)"}
    cells["E2"] = {"v": "=LET(product,LAMBDA(x,x*2),"
                          "product(21))"}
    wb = {"sangam_sheet": 1, "sheets": [
        {"name": "Data", "cells": cells}],
        "names": [{"name": "Fact",
                   "ref": "LAMBDA(n,n+1000)"}]}
    values = evaluate_workbook(wb)[0]
    assert values["E1"] == 1005
    assert values["E2"] == 42
    assert _value("=FACT(5)") == 120
    assert _value("=PRODUCT(B1:B4)") == 24


def test_wrap_and_choose_spill_into_empty_cells():
    from backend.spreadsheet import evaluate_workbook
    cells = _cells()
    cells["E1"] = {"v": "=WRAPROWS(B1:B4,2)"}
    cells["E4"] = {"v": "=CHOOSECOLS(A10:B11,2,1)"}
    wb = {"sangam_sheet": 1, "sheets": [
        {"name": "Data", "cells": cells}]}
    values = evaluate_workbook(wb)[0]
    assert [values["E1"], values["F1"],
            values["E2"], values["F2"]] == [1, 2, 3, 4]
    assert [values["E4"], values["F4"],
            values["E5"], values["F5"]] == [2, 1, 4, 3]
