"""P42-OFFICE: the bond-coupon family recorded in P41.

PRICE/YIELD, COUPDAYBS/COUPDAYS/COUPDAYSNC/COUPNCD/
COUPNUM/COUPPCD, DURATION/MDURATION, ACCRINT/ACCRINTM,
ODDFPRICE/ODDFYIELD, ODDLPRICE/ODDLYIELD and
PRICEDISC/YIELDDISC/PRICEMAT/YIELDMAT — 20 functions in
both engines (KNOWN_FUNCTIONS 371 -> 391). All are
pre-2007 spellings and ride bare in XLSX and ODS
(verified: LibreOffice 24.2.7.2 calculates them from
both formats and its conversions re-import with every
formula intact).

Expected values verified against LibreOffice
conversions both directions. Where Excel and
LibreOffice differ, Excel wins: domain errors are
#NUM! (LibreOffice Err:502), DURATION/MDURATION on
bases 1-3 keep the documented quasi-period weighting
(LibreOffice answers a little differently there;
bases 0/4 agree exactly), and ACCRINTM's 30/360 count
keeps YEARFRAC's February rule. ODDFPRICE/ODDFYIELD
read #VALUE! in LibreOffice for every valid shape
probed, so they follow the documented Excel cash-flow
structure (short first period pays the regular
coupon, long first pays its accrued quasi units) and
reduce exactly to PRICE on a regular first period.
ACCRINT's eighth calc_method argument is Excel's;
LibreOffice refuses it (Err:504) but preserves the
spelling.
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


def _book(formulas, extra=None):
    cells = {}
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


# ------------------------------------------------ coupon schedule
def test_coupon_schedule():
    settle = "DATE(2024,1,25)"
    maturity = "DATE(2028,11,15)"
    assert _value(f"=COUPNCD({settle},{maturity},2,0)") \
        == date(2024, 5, 15)
    assert _value(f"=COUPPCD({settle},{maturity},2,0)") \
        == date(2023, 11, 15)
    assert _value(f"=COUPNUM({settle},{maturity},2,0)") == 10
    assert _value(f"=COUPDAYS({settle},{maturity},2,0)") == 180
    assert _value(f"=COUPDAYBS({settle},{maturity},2,0)") == 70
    assert _value(f"=COUPDAYSNC({settle},{maturity},2,0)") \
        == 110
    # Basis 1 counts actual days in the period; basis 3
    # counts 365/frequency while the day counts stay
    # actual (verified).
    assert _value(f"=COUPDAYS({settle},{maturity},2,1)") == 182
    assert _value(f"=COUPDAYBS({settle},{maturity},2,1)") == 71
    assert _value(f"=COUPDAYSNC({settle},{maturity},2,1)") \
        == 111
    assert _value(f"=COUPDAYS({settle},{maturity},2,3)") \
        == 182.5
    # Settlement on a coupon date: it is the previous
    # date, the next is a full period away.
    on = "DATE(2024,5,15)"
    assert _value(f"=COUPPCD({on},{maturity},2,0)") \
        == date(2024, 5, 15)
    assert _value(f"=COUPNCD({on},{maturity},2,0)") \
        == date(2024, 11, 15)
    assert _value(f"=COUPNUM({on},{maturity},2,0)") == 9
    assert _value(f"=COUPDAYBS({on},{maturity},2,0)") == 0
    # Month-end maturity anchors every coupon at month
    # end; a 29th maturity clamps only in February.
    assert _value("=COUPNCD(DATE(2024,2,10),"
                  "DATE(2028,8,31),2,0)") == date(2024, 2, 29)
    assert _value("=COUPPCD(DATE(2024,3,10),"
                  "DATE(2028,8,31),2,0)") == date(2024, 2, 29)
    assert _value("=COUPNCD(DATE(2024,1,10),"
                  "DATE(2028,1,31),4,0)") == date(2024, 1, 31)
    assert _value("=COUPNCD(DATE(2023,2,10),"
                  "DATE(2028,8,29),2,0)") == date(2023, 2, 28)
    # Frequency and basis truncate; bad shapes are #NUM!.
    assert _value(f"=COUPNUM({settle},{maturity},2.9,0.9)") \
        == 10
    assert _value(f"=COUPNUM({settle},{maturity},3,0)") \
        == "#NUM!"
    assert _value(f"=COUPNUM({maturity},{settle},2,0)") \
        == "#NUM!"


def test_price_yield_duration():
    args = "DATE(2024,1,25),DATE(2028,11,15)"
    _close(f"=PRICE({args},0.0575,0.065,100,2,0)",
           96.9355695772679)
    _close(f"=PRICE({args},0.0575,0.065,100,1,0)",
           96.95882301174183)
    _close(f"=PRICE({args},0.0575,0.065,100,4,1)",
           96.92278684293046)
    _close(f"=YIELD({args},0.0575,96.9355695772679,100,2,0)",
           0.065)
    # A price above the zero-yield price solves to a
    # negative yield, as LibreOffice does (verified).
    _close(f"=YIELD({args},0.0575,200,100,2,0)",
           -0.0995987147937172)
    _close(f"=DURATION({args},0.0575,0.065,2,0)",
           4.21003167834554)
    _close(f"=MDURATION({args},0.0575,0.065,2,0)",
           4.07751252140004)
    # Zero rate and zero yield are honest values.
    _close(f"=PRICE({args},0,0.065,100,2,0)",
           73.5361835752325)
    _close(f"=PRICE({args},0.0575,0,100,2,0)",
           127.631944444444)
    _close(f"=DURATION({args},0,0.065,2,0)",
           4.80555555555556)
    # Domain errors are #NUM! (Excel; LibreOffice
    # spells them Err:502, verified).
    assert _value(f"=PRICE({args},-0.01,0.065,100,2,0)") \
        == "#NUM!"
    assert _value(f"=PRICE({args},0.0575,-0.065,100,2,0)") \
        == "#NUM!"
    assert _value(f"=PRICE({args},0.0575,0.065,-100,2,0)") \
        == "#NUM!"
    assert _value(f"=YIELD({args},0.0575,0,100,2,0)") \
        == "#NUM!"
    assert _value(f"=DURATION({args},0.0575,-0.01,2,0)") \
        == "#NUM!"


def test_accrued_interest():
    # All five bases, read back from LibreOffice.
    for basis, expected in (
            (0, 116.666666666667), (1, 116.986301369863),
            (2, 118.611111111111), (3, 116.986301369863),
            (4, 116.666666666667)):
        _close("=ACCRINT(DATE(2023,3,1),DATE(2023,8,31),"
               f"DATE(2024,5,1),0.1,1000,2,{basis})", expected)
    _close("=ACCRINT(DATE(2023,3,1),DATE(2023,8,31),"
           "DATE(2023,5,1),0.1,1000,2,0)", 16.6666666666667)
    # Excel's calc_method FALSE accrues from the first
    # interest date once settlement is past it;
    # LibreOffice refuses the eighth argument.
    _close("=ACCRINT(DATE(2023,3,1),DATE(2023,8,31),"
           "DATE(2024,5,1),0.1,1000,2,0,FALSE)",
           66.94444444444444)
    _close("=ACCRINT(DATE(2023,3,1),DATE(2023,8,31),"
           "DATE(2024,5,1),0.1,1000,2,0,TRUE)",
           116.666666666667)
    _close("=ACCRINTM(DATE(2023,4,1),DATE(2023,6,15),"
           "0.1,1000,3)", 20.5479452054795)
    # Par defaults to 1000 in ACCRINTM (verified).
    _close("=ACCRINTM(DATE(2024,3,1),DATE(2024,5,1),0.1)",
           16.6666666666667)
    # Basis 1 in ACCRINTM divides by the issue year's
    # length (verified across the year end).
    _close("=ACCRINTM(DATE(2023,8,31),DATE(2024,2,29),"
           "0.1,1000,1)", 49.8630136986301)
    _close("=ACCRINTM(DATE(2024,1,1),DATE(2024,7,1),"
           "0.1,1000,1)", 49.7267759562842)
    assert _value("=ACCRINT(DATE(2024,5,1),DATE(2024,8,31),"
                  "DATE(2024,5,1),0.1,1000,2,0)") == "#NUM!"
    assert _value("=ACCRINT(DATE(2024,3,1),DATE(2024,8,31),"
                  "DATE(2024,5,1),0,1000,2,0)") == "#NUM!"


def test_discount_and_maturity_securities():
    _close("=PRICEDISC(DATE(2024,1,25),DATE(2024,11,15),"
           "0.0525,100,0)", 95.7708333333333)
    _close("=YIELDDISC(DATE(2024,1,25),DATE(2024,11,15),"
           "97.975,100,0)", 0.0256574953146035)
    # Basis 1 divides by the settlement year's length,
    # as DISC does (verified).
    _close("=PRICEDISC(DATE(2023,11,11),DATE(2024,4,13),"
           "0.05,100,1)", 97.8904109589041)
    _close("=PRICEMAT(DATE(2024,2,15),DATE(2024,4,13),"
           "DATE(2023,11,11),0.061,0.061,0)",
           99.984498875557)
    _close("=YIELDMAT(DATE(2024,2,15),DATE(2024,4,13),"
           "DATE(2023,11,11),0.061,99.98449888,0)",
           0.0609999997258386)
    # Basis 1 spans carry YEARFRAC's actual/actual
    # fraction each (verified).
    _close("=PRICEMAT(DATE(2024,1,25),DATE(2024,4,13),"
           "DATE(2023,11,11),0.061,0.061,1)",
           99.9803308943657)
    assert _value("=PRICEDISC(DATE(2024,1,25),"
                  "DATE(2024,11,15),0,100,0)") == "#NUM!"
    assert _value("=YIELDMAT(DATE(2024,2,15),"
                  "DATE(2024,4,13),DATE(2023,11,11),"
                  "0.061,0,0)") == "#NUM!"


def test_odd_last_period():
    # All five bases, read back from LibreOffice.
    for basis, expected in (
            (0, 99.8782860147213), (1, 99.8759395207386),
            (2, 99.8769016984759), (3, 99.878795750864),
            (4, 99.8782860147213)):
        _close("=ODDLPRICE(DATE(2024,2,7),DATE(2024,6,15),"
               "DATE(2023,10,15),0.0375,0.0405,100,2,"
               f"{basis})", expected)
    _close("=ODDLYIELD(DATE(2024,2,7),DATE(2024,6,15),"
           "DATE(2023,10,15),0.0375,99.87828601,100,2,0)",
           0.040500000133307)
    # Settlement must sit inside the odd last period.
    assert _value("=ODDLPRICE(DATE(2023,2,7),"
                  "DATE(2024,6,15),DATE(2023,10,15),"
                  "0.0375,0.0405,100,2,0)") == "#NUM!"


def test_odd_first_period():
    # LibreOffice reads #VALUE! for ODDF* (verified for
    # short and long first periods, both formats), so
    # these pin the documented Excel structure: a
    # short first period pays the regular coupon and
    # accrues from issue; a long one pays its accrued
    # quasi units at the first coupon.
    _close("=ODDFPRICE(DATE(2023,11,11),DATE(2028,3,1),"
           "DATE(2023,10,15),DATE(2024,3,1),0.0575,"
           "0.0625,100,2,1)", 98.82255479514605)
    _close("=ODDFYIELD(DATE(2023,11,11),DATE(2028,3,1),"
           "DATE(2023,10,15),DATE(2024,3,1),0.0575,"
           "98.82255479514605,100,2,1)", 0.0625)
    _close("=ODDFPRICE(DATE(2023,12,1),DATE(2028,6,15),"
           "DATE(2023,8,1),DATE(2024,6,15),0.05,0.06,"
           "100,2,0)", 96.02233572876752)
    # Issued exactly at the quasi-period start, the
    # odd-first price is the regular PRICE.
    oddf = _value("=ODDFPRICE(DATE(2023,11,11),"
                  "DATE(2028,3,1),DATE(2023,9,1),"
                  "DATE(2024,3,1),0.0575,0.0625,100,2,1)")
    regular = _value("=PRICE(DATE(2023,11,11),"
                     "DATE(2028,3,1),0.0575,0.0625,"
                     "100,2,1)")
    assert math.isclose(oddf, regular, rel_tol=1e-12)
    assert _value("=ODDFPRICE(DATE(2024,11,11),"
                  "DATE(2028,3,1),DATE(2023,10,15),"
                  "DATE(2024,3,1),0.0575,0.0625,100,2,1)") \
        == "#NUM!"


# ------------------------------------------------ file spelling
def _file_wb():
    return _book([
        "=PRICE(DATE(2024,1,25),DATE(2028,11,15),"
        "0.0575,0.065,100,2,0)",
        "=COUPNCD(DATE(2024,1,25),DATE(2028,11,15),2,0)",
        "=ACCRINT(DATE(2023,3,1),DATE(2023,8,31),"
        "DATE(2024,5,1),0.1,1000,2,0)",
        "=ODDLPRICE(DATE(2024,2,7),DATE(2024,6,15),"
        "DATE(2023,10,15),0.0375,0.0405,100,2,0)",
        "=ODDFPRICE(DATE(2023,11,11),DATE(2028,3,1),"
        "DATE(2023,10,15),DATE(2024,3,1),0.0575,"
        "0.0625,100,2,1)",
        "=DURATION(DATE(2024,1,25),DATE(2028,11,15),"
        "0.0575,0.065,2,0)"])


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
    # Pre-2007 spellings ride bare and calculate in
    # LibreOffice (verified); no _xlfn. prefix.
    for spelled in ("PRICE(", "COUPNCD(", "ACCRINT(",
                    "ODDLPRICE(", "ODDFPRICE(", "DURATION("):
        assert spelled in text, spelled
    assert "_xlfn.PRICE" not in text
    assert "_xlfn.ODDFPRICE" not in text
    values = evaluate_workbook(import_xlsx(data))[0]
    assert math.isclose(values["K1"], 96.9355695772679,
                        rel_tol=1e-12)
    assert values["K2"] == date(2024, 5, 15)
    assert math.isclose(values["K5"], 98.82255479514605,
                        rel_tol=1e-12)


def test_ods_spelling_and_round_trip():
    from backend.spreadsheet import (
        evaluate_workbook,
        export_ods,
        import_ods,
    )
    data, _note = export_ods(_file_wb())
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        content = archive.read("content.xml").decode()
    # Native ODS spellings ride bare too (verified by
    # LibreOffice conversion both ways).
    for spelled in ("PRICE(", "COUPNCD(", "ACCRINT(",
                    "ODDLPRICE(", "ODDFPRICE(", "DURATION("):
        assert spelled in content, spelled
    assert "COM.MICROSOFT.PRICE" not in content
    values = evaluate_workbook(import_ods(data))[0]
    assert math.isclose(values["K1"], 96.9355695772679,
                        rel_tol=1e-12)
    assert values["K2"] == date(2024, 5, 15)
    assert math.isclose(values["K4"], 99.8782860147213,
                        rel_tol=1e-12)


def test_defined_name_cannot_shadow_new_functions():
    from backend.spreadsheet import defined_name_from_spec
    for name in ("PRICE", "YIELD", "ACCRINT", "COUPNCD",
                 "DURATION", "ODDFPRICE", "PRICEMAT"):
        result = defined_name_from_spec(
            {"name": name, "ref": "Data!$A$1"},
            [], ["Data"])
        assert "entry" not in result, name
        assert "formula word" in result["error"], name


def test_existing_defined_name_keeps_its_meaning():
    from backend.spreadsheet import evaluate_workbook
    wb = _book(["=Price(5)", "=Duration(5)"])
    wb["names"] = [
        {"name": "Price", "ref": "LAMBDA(n,n+1000)"},
        {"name": "Duration", "ref": "LAMBDA(n,n+2000)"}]
    # As with the P36-P41 families, an existing defined
    # name keeps its meaning over the new function.
    values = evaluate_workbook(wb)[0]
    assert values["K1"] == 1005
    assert values["K2"] == 2005


# ------------------------------------------------------- JS mirror
def test_js_mirror_p42_family():
    script = """
import * as C from './mainfiles/frontend/js/features/create/spreadsheet_core.js';
const wb = JSON.parse(process.argv[1]);
const book = C.normalizeWorkbook(wb);
console.log(JSON.stringify(C.evaluateWorkbook(book)[0]));
"""
    formulas = [
        "=PRICE(DATE(2024,1,25),DATE(2028,11,15),"
        "0.0575,0.065,100,2,0)",
        "=YIELD(DATE(2024,1,25),DATE(2028,11,15),"
        "0.0575,96.9355695772679,100,2,0)",
        "=COUPNUM(DATE(2024,1,25),DATE(2028,11,15),2,0)",
        "=COUPDAYS(DATE(2024,1,25),DATE(2028,11,15),2,1)",
        "=COUPDAYBS(DATE(2024,1,25),DATE(2028,11,15),2,0)",
        "=COUPDAYSNC(DATE(2024,1,25),DATE(2028,11,15),2,0)",
        "=DURATION(DATE(2024,1,25),DATE(2028,11,15),"
        "0.0575,0.065,2,0)",
        "=MDURATION(DATE(2024,1,25),DATE(2028,11,15),"
        "0.0575,0.065,2,0)",
        "=ACCRINT(DATE(2023,3,1),DATE(2023,8,31),"
        "DATE(2024,5,1),0.1,1000,2,0,FALSE)",
        "=ACCRINTM(DATE(2023,8,31),DATE(2024,2,29),"
        "0.1,1000,1)",
        "=PRICEDISC(DATE(2024,1,25),DATE(2024,11,15),"
        "0.0525,100,0)",
        "=YIELDDISC(DATE(2024,1,25),DATE(2024,11,15),"
        "97.975,100,0)",
        "=PRICEMAT(DATE(2024,1,25),DATE(2024,4,13),"
        "DATE(2023,11,11),0.061,0.061,1)",
        "=YIELDMAT(DATE(2024,2,15),DATE(2024,4,13),"
        "DATE(2023,11,11),0.061,99.98449888,0)",
        "=ODDLPRICE(DATE(2024,2,7),DATE(2024,6,15),"
        "DATE(2023,10,15),0.0375,0.0405,100,2,1)",
        "=ODDLYIELD(DATE(2024,2,7),DATE(2024,6,15),"
        "DATE(2023,10,15),0.0375,99.87828601,100,2,0)",
        "=ODDFPRICE(DATE(2023,11,11),DATE(2028,3,1),"
        "DATE(2023,10,15),DATE(2024,3,1),0.0575,"
        "0.0625,100,2,1)",
        "=ODDFPRICE(DATE(2023,12,1),DATE(2028,6,15),"
        "DATE(2023,8,1),DATE(2024,6,15),0.05,0.06,"
        "100,2,0)",
        "=COUPNCD(DATE(2024,2,10),DATE(2028,8,31),2,0)",
        "=PRICE(DATE(2024,1,25),DATE(2028,11,15),"
        "0.0575,-0.065,100,2,0)"]
    result = subprocess.run(
        ["node", "--input-type=module", "-e", script,
         json.dumps(_book(formulas))],
        check=False, cwd=_ROOT, capture_output=True,
        text=True, timeout=60)
    assert result.returncode == 0, result.stderr
    values = json.loads(result.stdout)
    expected = [
        96.9355695772679, 0.065, 10, 182, 70, 110,
        4.21003167834554, 4.07751252140004,
        66.94444444444444, 49.8630136986301,
        95.7708333333333, 0.0256574953146035,
        99.9803308943657, 0.0609999997258386,
        99.8759395207386, 0.040500000133307,
        98.82255479514605, 96.02233572876752,
        "2024-02-29", "#NUM!"]
    for i, want in enumerate(expected, 1):
        got = values[f"K{i}"]
        if isinstance(got, str) and "T" in got:
            got = got[:10]
        if isinstance(want, float):
            assert math.isclose(got, want, rel_tol=1e-12), \
                (i, got, want)
        else:
            assert got == want, (i, got, want)
