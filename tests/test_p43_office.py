"""P43-OFFICE: SUBTOTAL/AGGREGATE, the French
depreciation pair recorded in P42, ISERR/ERROR.TYPE.

SUBTOTAL and AGGREGATE are the filtered-total pair an
ordinary sheet uses daily; both read #NAME? before.
AMORDEGRC/AMORLINC close the last financial leftover
P42 recorded. Six functions in both engines
(KNOWN_FUNCTIONS 391 -> 397), plus ROW/COLUMN of a
range returning its row/column numbers as an array
(the shape AGGREGATE's ignore-errors pattern divides
by a condition) and tolerant array evaluation inside
AGGREGATE's ignore-errors options, so error elements
are skipped instead of aborting the expression.

Expected values verified against LibreOffice 24.2.7.2
conversions both directions. Where Excel and
LibreOffice differ, Excel wins: bad function/options
numbers are #VALUE! (LibreOffice Err:502), MODE with
no repeat is #N/A and MEDIAN of nothing #NUM!
(LibreOffice #VALUE!), AMOR domain errors are #NUM!
(LibreOffice Err:502), and a LARGE/SMALL k outside
the data is #NUM! (LibreOffice #VALUE!). AGGREGATE is
Excel 2010, so it rides _xlfn. in XLSX and
COM.MICROSOFT. in ODS (bare reads #NAME? in
LibreOffice from both); the other five are pre-2007
and ride bare.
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


def _book(formulas, extra=None, **sheet):
    cells = {f"A{i}": {"v": str(v)} for i, v in
             enumerate([10, 20, 30, 40], 1)}
    cells["A5"] = {"v": "text"}
    cells["A6"] = {"v": "=1/0"}
    if extra:
        cells.update(extra)
    for i, formula in enumerate(formulas, 1):
        cells[f"K{i}"] = {"v": formula}
    return {"sangam_sheet": 1, "sheets": [
        {"name": "Data", "cells": cells, **sheet}]}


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


# ----------------------------------------------------- SUBTOTAL
def test_subtotal_functions():
    formulas = [f"=SUBTOTAL({fn},A1:A4)"
                for fn in range(1, 12)]
    results = _values(formulas)
    assert results[0] == 25          # AVERAGE
    assert results[1] == 4           # COUNT
    assert results[2] == 4           # COUNTA
    assert results[3] == 40          # MAX
    assert results[4] == 10          # MIN
    assert results[5] == 240000      # PRODUCT
    assert math.isclose(results[6], 12.909944487358056)
    assert math.isclose(results[7], 11.180339887498949)
    assert results[8] == 100         # SUM
    assert math.isclose(results[9], 166.66666666666666)
    assert results[10] == 125        # VARP
    # Text is ignored by the numeric functions, counted
    # by COUNTA; an error cell propagates except that
    # COUNT ignores it and COUNTA counts it (verified).
    assert _value("=SUBTOTAL(9,A1:A5)") == 100
    assert _value("=SUBTOTAL(3,A1:A5)") == 5
    assert _value("=SUBTOTAL(9,A1:A6)") == "#DIV/0!"
    assert _value("=SUBTOTAL(2,A1:A6)") == 4
    assert _value("=SUBTOTAL(3,A1:A6)") == 6
    # Several refs, and direct values (TRUE is 1, a
    # date its serial — verified).
    assert _value("=SUBTOTAL(9,A1:A2,A3:A4)") == 100
    assert _value("=SUBTOTAL(9,5)") == 5
    assert _value("=SUBTOTAL(9,TRUE)") == 1
    assert _value("=SUBTOTAL(2,TRUE)") == 1
    assert _value("=SUBTOTAL(9,DATE(2024,1,1))") == 45292
    # An array expression is not a reference (verified
    # #VALUE!); bad function numbers too (Excel;
    # LibreOffice Err:502). The number truncates.
    assert _value("=SUBTOTAL(9,A1:A4*2)") == "#VALUE!"
    for bad in (0, 12, 100, 112):
        assert _value(f"=SUBTOTAL({bad},A1:A4)") \
            == "#VALUE!", bad
    assert _value("=SUBTOTAL(9.9,A1:A4)") == 100
    assert _value("=SUBTOTAL(9)") == "#VALUE!"
    # Nothing to average is #DIV/0!; MAX/MIN/PRODUCT of
    # nothing are 0 (verified).
    assert _value("=SUBTOTAL(1,A5:A5)") == "#DIV/0!"
    assert _value("=SUBTOTAL(4,A5:A5)") == 0
    assert _value("=SUBTOTAL(6,A5:A5)") == 0
    assert _value("=SUBTOTAL(7,A1:A1)") == "#DIV/0!"
    assert _value("=SUBTOTAL(8,A1:A1)") == 0


def test_subtotal_hidden_and_filtered():
    hidden = {"hidden_rows": [3]}
    # 1-11 include manually hidden rows, 101-111 skip
    # them (verified against LibreOffice, row 3 hidden
    # in the file).
    assert _value("=SUBTOTAL(9,A1:A4)", **hidden) == 100
    assert _value("=SUBTOTAL(109,A1:A4)", **hidden) == 70
    assert _value("=SUBTOTAL(103,A1:A5)", **hidden) == 4
    assert _value("=SUBTOTAL(102,A1:A5)", **hidden) == 3
    assert _value("=SUBTOTAL(109,A3)", **hidden) == 0
    # Filter-hidden rows never count in a SUBTOTAL,
    # whichever number (Excel). Only row 2 shows under
    # a "contains 2" filter on column A.
    filtered = {"filter": [{"col": 1, "text": "2"}]}
    assert _value("=SUBTOTAL(9,A1:A4)", **filtered) == 20
    assert _value("=SUBTOTAL(109,A1:A4)", **filtered) == 20
    assert _value("=SUBTOTAL(3,A1:A4)", **filtered) == 1


def test_nested_subtotals_are_ignored_in_ranges():
    extra = {
        "B1": {"v": "=SUBTOTAL(9,A1:A2)"},
        "B2": {"v": "=1+SUBTOTAL(9,A1:A2)"},
        "B3": {"v": "=AGGREGATE(9,6,A1:A2)"},
        "C1": {"v": "5"}, "C2": {"v": "5"}, "C3": {"v": "5"},
    }
    # Any SUBTOTAL/AGGREGATE call anywhere in a ranged
    # cell's formula excludes it (verified for the
    # wrapped shapes too); a direct single-cell
    # reference to a subtotal still counts.
    for row in (1, 2, 3):
        assert _value(f"=SUBTOTAL(9,B{row}:C{row})",
                      extra=extra) == 5, row
        assert _value(f"=AGGREGATE(9,0,B{row}:C{row})",
                      extra=extra) == 5, row
        assert _value(f"=AGGREGATE(9,4,B{row}:C{row})",
                      extra=extra) == (36 if row == 2
                                        else 35), row
    assert _value("=SUBTOTAL(9,B1:B1)", extra=extra) == 0
    assert _value("=SUBTOTAL(9,B1)", extra=extra) == 30
    assert _value("=SUBTOTAL(9,B1,B2)", extra=extra) == 61
    assert _value("=AGGREGATE(9,0,B1)", extra=extra) == 30


# ---------------------------------------------------- AGGREGATE
def test_aggregate_options():
    hidden = {"hidden_rows": [3]}
    # Ignore errors: 2/3/6/7; include: 0/1/4/5
    # (verified). A single error reference and a bare
    # error expression are skipped too (verified 0).
    assert _value("=AGGREGATE(9,6,A1:A6)") == 100
    assert _value("=AGGREGATE(9,2,A1:A6)") == 100
    assert _value("=AGGREGATE(9,4,A1:A6)") == "#DIV/0!"
    assert _value("=AGGREGATE(9,6,A6)") == 0
    assert _value("=AGGREGATE(9,6,1/0)") == 0
    assert _value("=AGGREGATE(3,6,A1:A6)") == 5
    assert _value("=AGGREGATE(3,4,A1:A6)") == 6
    assert _value("=AGGREGATE(2,4,A1:A6)") == 4
    # Ignore hidden rows: 1/3/5/7 (verified, row 3
    # hidden in the file).
    for options, expected in ((0, 100), (1, 70), (4, 100),
                              (5, 70), (6, 100), (7, 70)):
        assert _value(f"=AGGREGATE(9,{options},A1:A4)",
                      **hidden) == expected, options
    assert _value("=AGGREGATE(9,7,A1:A6)", **hidden) == 70
    # Filter-hidden rows follow the hidden option
    # (unlike SUBTOTAL, which always skips them).
    filtered = {"filter": [{"col": 1, "text": "2"}]}
    assert _value("=AGGREGATE(9,4,A1:A4)",
                  **filtered) == 100
    assert _value("=AGGREGATE(9,5,A1:A4)",
                  **filtered) == 20
    # Several refs for functions 1-13 (verified); bad
    # function/options numbers are #VALUE! (Excel;
    # LibreOffice Err:502); both truncate.
    assert _value("=AGGREGATE(9,6,A1:A2,A3:A4)") == 100
    assert _value("=AGGREGATE(9,6,A1:A4,2)") == 102
    assert _value("=AGGREGATE(20,6,A1:A4)") == "#VALUE!"
    assert _value("=AGGREGATE(9,8,A1:A4)") == "#VALUE!"
    assert _value("=AGGREGATE(9,-1,A1:A4)") == "#VALUE!"
    assert _value("=AGGREGATE(9.9,6.9,A1:A4)") == 100


def test_aggregate_k_functions_and_array_form():
    assert _value("=AGGREGATE(12,6,A1:A4)") == 25
    assert _value("=AGGREGATE(13,6,A1:A4)") == "#N/A"
    assert _value("=AGGREGATE(14,6,A1:A4,2)") == 30
    assert _value("=AGGREGATE(15,6,A1:A4,2)") == 20
    _close("=AGGREGATE(16,6,A1:A4,0.5)", 25)
    _close("=AGGREGATE(17,6,A1:A4,1)", 17.5)
    _close("=AGGREGATE(18,6,A1:A4,0.5)", 25)
    _close("=AGGREGATE(19,6,A1:A4,1)", 12.5)
    # k is required for 14-19 and only one array/ref
    # rides with it; a k outside the data is #NUM!
    # (Excel; LibreOffice #VALUE!/Err:502).
    assert _value("=AGGREGATE(14,6,A1:A4)") == "#VALUE!"
    assert _value("=AGGREGATE(14,6,A1:A4,A1,2)") \
        == "#VALUE!"
    assert _value("=AGGREGATE(14,6,A1:A4,0)") == "#NUM!"
    assert _value("=AGGREGATE(14,6,A1:A4,5)") == "#NUM!"
    assert _value("=AGGREGATE(16,6,A1:A4,1.5)") == "#NUM!"
    assert _value("=AGGREGATE(17,6,A1:A4,5)") == "#NUM!"
    assert _value("=AGGREGATE(18,6,A1:A4,0)") == "#NUM!"
    assert _value("=AGGREGATE(19,6,A1:A4,0)") == "#NUM!"
    assert _value("=AGGREGATE(12,6,A5:A5)") == "#NUM!"
    # The array form, including the ignore-errors
    # pattern that divides by a condition: the
    # #DIV/0! elements are skipped, not fatal
    # (verified against LibreOffice).
    assert _value("=AGGREGATE(9,6,A1:A4*2)") == 200
    assert _value(
        "=AGGREGATE(15,6,ROW(A1:A4)/(A1:A4>15),1)") == 2
    assert _value(
        "=AGGREGATE(15,6,ROW(A1:A4)/(A1:A4>15),2)") == 3
    assert _value(
        "=AGGREGATE(15,4,ROW(A1:A4)/(A1:A4>15),1)") \
        == "#DIV/0!"
    # ROW/COLUMN of a range is its numbers as an
    # array; a single cell stays scalar.
    assert _value("=SUM(ROW(A1:A4))") == 10
    assert _value("=SUM(COLUMN(A1:D1))") == 10
    assert _value("=ROW(A3)") == 3
    assert _value("=COLUMN(C1)") == 3


# --------------------------------------------------------- AMOR
def test_amorlinc():
    base = "2400,DATE(2008,8,19),DATE(2008,12,31),300"
    # Period 0 is the prorated first period; 1-5 the
    # full annual amount; 6 takes what is left down
    # to salvage; then 0 (all verified).
    _close(f"=AMORLINC({base},0,0.15,1)",
           131.8032786885246)
    for period in range(1, 6):
        _close(f"=AMORLINC({base},{period},0.15,1)", 360)
    _close(f"=AMORLINC({base},6,0.15,1)",
           168.1967213114754)
    assert _value(f"=AMORLINC({base},7,0.15,1)") == 0
    # The first period prorates by YEARFRAC on every
    # basis, basis 2 included (verified).
    for basis, expected in ((0, 132), (2, 134),
                            (3, 132.16438356164383),
                            (4, 131)):
        _close(f"=AMORLINC({base},0,0.15,{basis})",
               expected)
    # Salvage caps the cumulative total mid-schedule.
    _close("=AMORLINC(1000,DATE(2023,7,1),"
           "DATE(2023,12,31),900,0,0.1,1)",
           50.13698630136986)
    _close("=AMORLINC(1000,DATE(2023,7,1),"
           "DATE(2023,12,31),900,1,0.1,1)",
           49.86301369863014)
    assert _value("=AMORLINC(1000,DATE(2023,7,1),"
                  "DATE(2023,12,31),900,2,0.1,1)") == 0
    # Basis defaults to 0; period truncates.
    _close("=AMORLINC(1000,DATE(2024,1,1),"
           "DATE(2024,12,31),0,0,0.1)", 100)
    _close("=AMORLINC(1000,DATE(2024,1,1),"
           "DATE(2024,12,31),0,1.9,0.1,1)", 100)


def test_amordegrc():
    base = "2400,DATE(2008,8,19),DATE(2008,12,31),300"
    # Declining balance at rate x coefficient (life
    # 6.67 years -> 2.5), rounded each period; the
    # final split takes half the book once a
    # declining period would go under salvage, then
    # 0 (all verified).
    expected = [330, 776, 485, 303, 190, 158, 0]
    for period, want in enumerate(expected):
        assert _value(
            f"=AMORDEGRC({base},{period},0.15,1)") == want, \
            period
    # Coefficient boundaries by life: under 3 years
    # 1, 3 to under 5 years 1.5, 5-6 years 2, over
    # 6 years 2.5 (verified at the boundaries).
    for rate, want in (("0.5", 251), ("1/3", 251),
                       ("0.25", 235), ("1/5", 240),
                       ("1/6", 223), ("0.1", 188)):
        assert _value(
            "=AMORDEGRC(1000,DATE(2024,1,1),"
            f"DATE(2024,12,31),0,1,{rate},1)") == want, rate
    # Salvage reached mid-schedule: split, then 0 —
    # even when the remaining half sits under
    # salvage (verified).
    sequence = [_value(
        "=AMORDEGRC(1000,DATE(2024,1,1),"
        f"DATE(2024,12,31),500,{period},0.1,1)")
        for period in range(4)]
    assert sequence == [249, 188, 282, 0]
    # No salvage: the balance keeps declining, never
    # splitting (verified out to period 13).
    assert _value("=AMORDEGRC(1000,DATE(2024,1,1),"
                  "DATE(2024,12,31),0,13,0.1,1)") == 6


def test_amor_domain_errors():
    # #NUM! in Excel (LibreOffice Err:502, verified).
    for formula in (
            "=AMORLINC(0,DATE(2024,1,1),DATE(2024,12,31),"
            "0,1,0.1,1)",
            "=AMORLINC(-1000,DATE(2024,1,1),"
            "DATE(2024,12,31),0,1,0.1,1)",
            "=AMORDEGRC(1000,DATE(2024,12,31),"
            "DATE(2024,1,1),0,1,0.1,1)",
            "=AMORLINC(1000,DATE(2024,1,1),"
            "DATE(2024,12,31),-5,1,0.1,1)",
            "=AMORLINC(1000,DATE(2024,1,1),"
            "DATE(2024,12,31),1500,1,0.1,1)",
            "=AMORDEGRC(1000,DATE(2024,1,1),"
            "DATE(2024,12,31),0,-1,0.1,1)",
            "=AMORLINC(1000,DATE(2024,1,1),"
            "DATE(2024,12,31),0,1,0,1)",
            "=AMORLINC(1000,DATE(2024,1,1),"
            "DATE(2024,12,31),0,1,0.1,5)"):
        assert _value(formula) == "#NUM!", formula


# -------------------------------------------------- ISERR/TYPE
def test_iserr_and_error_type():
    assert _value("=ISERR(1/0)") is True
    assert _value("=ISERR(NA())") is False
    assert _value("=ISERR(5)") is False
    assert _value("=ISERR(A6)") is True
    for formula, want in (
            ("=ERROR.TYPE(NA())", 7),
            ("=ERROR.TYPE(1/0)", 2),
            ("=ERROR.TYPE(#VALUE!)", 3),
            ("=ERROR.TYPE(#REF!)", 4),
            ("=ERROR.TYPE(#NAME?)", 5),
            ("=ERROR.TYPE(#NUM!)", 6),
            ("=ERROR.TYPE(A6)", 2)):
        assert _value(formula) == want, formula
    assert _value("=ERROR.TYPE(5)") == "#N/A"


# ------------------------------------------------- file spelling
def _file_wb():
    return _book([
        "=SUBTOTAL(109,A1:A4)",
        "=AGGREGATE(9,6,A1:A6)",
        "=AGGREGATE(15,6,ROW(A1:A4)/(A1:A4>15),1)",
        "=AMORLINC(2400,DATE(2008,8,19),"
        "DATE(2008,12,31),300,1,0.15,1)",
        "=AMORDEGRC(2400,DATE(2008,8,19),"
        "DATE(2008,12,31),300,1,0.15,1)",
        "=ISERR(1/0)",
        "=ERROR.TYPE(NA())"], hidden_rows=[3])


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
    # AGGREGATE rides _xlfn. (bare reads #NAME? in
    # LibreOffice, verified); the rest ride bare.
    assert "_xlfn.AGGREGATE(" in text
    for spelled in ("SUBTOTAL(", "AMORLINC(",
                    "AMORDEGRC(", "ISERR(",
                    "ERROR.TYPE("):
        assert spelled in text, spelled
    assert "_xlfn.SUBTOTAL" not in text
    values = evaluate_workbook(import_xlsx(data))[0]
    assert values["K1"] == 70
    assert values["K2"] == 100
    assert values["K3"] == 2
    assert values["K4"] == 360
    assert values["K5"] == 776
    assert values["K6"] is True
    assert values["K7"] == 7


def test_ods_spelling_and_round_trip():
    from backend.spreadsheet import (
        evaluate_workbook,
        export_ods,
        import_ods,
    )
    data, _note = export_ods(_file_wb())
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        content = archive.read("content.xml").decode()
    # AGGREGATE rides COM.MICROSOFT. in ODS (verified
    # by LibreOffice conversion; bare reads #NAME?);
    # the rest ride bare.
    assert "COM.MICROSOFT.AGGREGATE(" in content
    for spelled in ("SUBTOTAL(", "AMORLINC(",
                    "AMORDEGRC(", "ISERR(",
                    "ERROR.TYPE("):
        assert spelled in content, spelled
    values = evaluate_workbook(import_ods(data))[0]
    assert values["K1"] == 70
    assert values["K2"] == 100
    assert values["K5"] == 776
    assert values["K7"] == 7


def test_defined_name_cannot_shadow_new_functions():
    from backend.spreadsheet import defined_name_from_spec
    for name in ("SUBTOTAL", "AGGREGATE", "AMORDEGRC",
                 "AMORLINC", "ISERR"):
        result = defined_name_from_spec(
            {"name": name, "ref": "Data!$A$1"},
            [], ["Data"])
        assert "entry" not in result, name
        assert "formula word" in result["error"], name


def test_existing_defined_name_keeps_its_meaning():
    from backend.spreadsheet import evaluate_workbook
    wb = _book(["=Subtotal(5)", "=Aggregate(5)"])
    wb["names"] = [
        {"name": "Subtotal", "ref": "LAMBDA(n,n+1000)"},
        {"name": "Aggregate", "ref": "LAMBDA(n,n+2000)"}]
    values = evaluate_workbook(wb)[0]
    assert values["K1"] == 1005
    assert values["K2"] == 2005


# ------------------------------------------------------- JS mirror
def test_js_mirror_p43_family():
    script = """
import * as C from './mainfiles/frontend/js/features/create/spreadsheet_core.js';
const wb = JSON.parse(process.argv[1]);
const book = C.normalizeWorkbook(wb);
console.log(JSON.stringify(C.evaluateWorkbook(book)[0]));
"""
    extra = {"B1": {"v": "=SUBTOTAL(9,A1:A2)"},
             "C1": {"v": "5"}}
    formulas = [
        "=SUBTOTAL(9,A1:A4)", "=SUBTOTAL(109,A1:A4)",
        "=SUBTOTAL(1,A1:A4)", "=SUBTOTAL(3,A1:A6)",
        "=SUBTOTAL(2,A1:A6)", "=SUBTOTAL(9,B1:C1)",
        "=SUBTOTAL(9,B1)", "=AGGREGATE(9,6,A1:A6)",
        "=AGGREGATE(9,5,A1:A4)", "=AGGREGATE(9,4,A1:A6)",
        "=AGGREGATE(15,6,ROW(A1:A4)/(A1:A4>15),2)",
        "=AGGREGATE(14,6,A1:A4,2)",
        "=AGGREGATE(17,6,A1:A4,1)",
        "=AGGREGATE(13,6,A1:A4)",
        "=AMORLINC(2400,DATE(2008,8,19),"
        "DATE(2008,12,31),300,0,0.15,1)",
        "=AMORLINC(2400,DATE(2008,8,19),"
        "DATE(2008,12,31),300,6,0.15,1)",
        "=AMORDEGRC(2400,DATE(2008,8,19),"
        "DATE(2008,12,31),300,5,0.15,1)",
        "=AMORDEGRC(1000,DATE(2024,1,1),"
        "DATE(2024,12,31),500,2,0.1,1)",
        "=ISERR(NA())", "=ERROR.TYPE(1/0)",
        "=SUM(ROW(A1:A4))", "=SUM(COLUMN(A1:D1))"]
    wb = _book(formulas, extra=extra, hidden_rows=[3])
    result = subprocess.run(
        ["node", "--input-type=module", "-e", script,
         json.dumps(wb)],
        check=False, cwd=_ROOT, capture_output=True,
        text=True, timeout=60)
    assert result.returncode == 0, result.stderr
    values = json.loads(result.stdout)
    expected = [
        100, 70, 25, 6, 4, 5, 30, 100, 70, "#DIV/0!",
        3, 30, 17.5, "#N/A", 131.8032786885246,
        168.1967213114754, 158, 282, False, 2, 10, 10]
    for i, want in enumerate(expected, 1):
        got = values[f"K{i}"]
        if isinstance(want, float):
            assert math.isclose(got, want, rel_tol=1e-12), \
                (i, got, want)
        else:
            assert got == want, (i, got, want)
