"""P39-OFFICE: the P38-recorded financial/statistical tail.

Shape statistics (SKEW, SKEW.P, KURT, AVEDEV, DEVSQ,
TRIMMEAN, PERCENTRANK/.INC/.EXC) and the classic
financial tail (DOLLARDE/DOLLARFR, FVSCHEDULE,
CUMIPMT/CUMPRINC, ISPMT, PDURATION, RRI, DB, VDB,
DISC/INTRATE/RECEIVED, TBILLEQ/TBILLPRICE/TBILLYIELD)
in both engines, plus a fix found on the way: a type-1
first IPMT/PPMT payment carries no interest.

Expected values verified against LibreOffice 24.2.7.2
conversions. Where Excel and LibreOffice differ, Excel
wins: error codes (#NUM!/#DIV/0!/#N/A where LibreOffice
spells #VALUE!), and TBILL* day counts (Excel counts
actual days to maturity; LibreOffice counts DAYS360+1,
verified — the TBILL dates below are ones where the
two counts agree, so LibreOffice calculates them too).
DISC/INTRATE/RECEIVED basis 1 counts actual days over
the settlement year's length (verified across year
ends, where it differs from YEARFRAC basis 1).
SKEW.P/PERCENTRANK.INC/.EXC/PDURATION/RRI ride _xlfn.
in XLSX (bare they read #NAME? in LibreOffice,
verified); in ODS PERCENTRANK.INC/.EXC ride
COM.MICROSOFT.*, SKEW.P its native SKEWP spelling and
PDURATION/RRI bare (all verified by conversion). The
rest of the tail is old enough to ride bare in both.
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
    cells = {f"A{i}": {"v": str(v)} for i, v in
             enumerate([2, 4, 4, 4, 5, 5, 7, 9], 1)}
    cells.update({f"D{i}": {"v": str(v)} for i, v in
                  enumerate([0.09, 0.11, 0.1], 1)})
    return cells


def _book(formulas, extra=None):
    cells = _cells()
    if extra:
        cells.update(extra)
    for i, formula in enumerate(formulas, 1):
        cells[f"E{i}"] = {"v": formula}
    return {"sangam_sheet": 1, "sheets": [
        {"name": "Data", "cells": cells}]}


def _value(formula):
    from backend.spreadsheet import evaluate_workbook
    return evaluate_workbook(_book([formula]))[0].get("E1")


def _close(formula, expected):
    result = _value(formula)
    assert isinstance(result, (int, float)) \
        and not isinstance(result, bool), (formula, result)
    assert math.isclose(result, expected, rel_tol=1e-12), \
        (formula, result, expected)


# ------------------------------------------------ statistics
def test_skew_kurt_avedev_devsq():
    # Every value read back from LibreOffice 24.2.7.2.
    _close("=SKEW(A1:A8)", 0.8184875533568)
    _close("=SKEW.P(A1:A8)", 0.65625)
    _close("=SKEW(1,2,9)", 1.63005916171189)
    _close("=KURT(A1:A8)", 0.940625)
    _close("=KURT(1,2,3,9,10)", -2.96326530612245)
    assert _value("=AVEDEV(A1:A8)") == 1.5
    assert _value("=DEVSQ(A1:A8)") == 32
    assert _value("=AVEDEV(5)") == 0
    # Too few values or no spread is #DIV/0! (Excel;
    # LibreOffice #VALUE! for a constant SKEW).
    assert _value("=SKEW(1,2)") == "#DIV/0!"
    assert _value("=SKEW(5,5,5)") == "#DIV/0!"
    assert _value("=SKEW.P(5)") == "#DIV/0!"
    assert _value("=SKEW.P(5,5)") == "#DIV/0!"
    assert _value("=KURT(1,2,3)") == "#DIV/0!"
    assert _value("=KURT(5,5,5,5)") == "#DIV/0!"
    assert _value("=AVEDEV(C1:C3)") == "#NUM!"
    assert _value("=DEVSQ(C1:C3)") == "#DIV/0!"


def test_trimmean():
    _close("=TRIMMEAN(A1:A8,0.25)", 4.83333333333333)
    # The excluded count rounds down to an even number:
    # 0.3*8 = 2.4 excludes 2, 0.99*8 excludes 6.
    _close("=TRIMMEAN(A1:A8,0.3)", 4.83333333333333)
    assert _value("=TRIMMEAN(A1:A8,0.99)") == 4.5
    assert _value("=TRIMMEAN(A1:A8,0)") == 5
    # Percent outside [0, 1) is #NUM! (Excel;
    # LibreOffice #VALUE!, verified).
    assert _value("=TRIMMEAN(A1:A8,1)") == "#NUM!"
    assert _value("=TRIMMEAN(A1:A8,-0.1)") == "#NUM!"
    assert _value("=TRIMMEAN(C1:C3,0.2)") == "#NUM!"


def test_percentrank_family():
    assert _value("=PERCENTRANK(A1:A8,5)") == 0.571
    assert _value("=PERCENTRANK.INC(A1:A8,5)") == 0.571
    assert _value("=PERCENTRANK.EXC(A1:A8,5)") == 0.556
    assert _value("=PERCENTRANK.INC(A1:A8,2)") == 0
    assert _value("=PERCENTRANK.INC(A1:A8,9)") == 1
    assert _value("=PERCENTRANK.EXC(A1:A8,2)") == 0.111
    assert _value("=PERCENTRANK.EXC(A1:A8,9)") == 0.889
    # Interpolated between values, rounded to the
    # significance digits (3 by default).
    assert _value("=PERCENTRANK.INC(A1:A8,6)") == 0.786
    assert _value("=PERCENTRANK.EXC(A1:A8,6)") == 0.722
    assert _value("=PERCENTRANK.INC(A1:A8,6,1)") == 0.8
    assert _value("=PERCENTRANK.INC(A1:A8,6,2.9)") == 0.79
    assert _value("=PERCENTRANK.EXC(A1:A8,6,5)") == 0.72222
    # A repeated value ranks at its first occurrence.
    assert _value("=PERCENTRANK.INC(A1:A8,4)") == 0.143
    assert _value("=PERCENTRANK.EXC(A1:A8,4)") == 0.222
    # Outside the data is #N/A, significance under 1 is
    # #NUM! (Excel; LibreOffice #VALUE!, verified).
    assert _value("=PERCENTRANK.INC(A1:A8,10)") == "#N/A"
    assert _value("=PERCENTRANK.INC(A1:A8,1)") == "#N/A"
    assert _value("=PERCENTRANK.EXC(A1:A8,10)") == "#N/A"
    assert _value("=PERCENTRANK.INC(A1:A8,6,0)") == "#NUM!"


# ------------------------------------------------ financial
def test_dollarde_dollarfr_fvschedule():
    assert _value("=DOLLARDE(1.02,16)") == 1.125
    _close("=DOLLARDE(1.1,32)", 1.3125)
    assert _value("=DOLLARDE(-1.02,16)") == -1.125
    assert _value("=DOLLARFR(1.125,16)") == 1.02
    assert _value("=DOLLARFR(1.25,8)") == 1.2
    assert _value("=DOLLARDE(1.02,16.9)") == 1.125
    assert _value("=DOLLARDE(1.02,0)") == "#DIV/0!"
    assert _value("=DOLLARDE(1.02,-16)") == "#NUM!"
    _close("=FVSCHEDULE(1000,D1:D3)", 1330.89)
    assert _value("=FVSCHEDULE(1000,0.1)") == 1100
    assert _value("=FVSCHEDULE(1000,C1:C3)") == 1000


def test_cumipmt_cumprinc_ispmt():
    _close("=CUMIPMT(0.1/12,360,125000,13,24,0)",
           -12395.9656424464)
    _close("=CUMPRINC(0.1/12,360,125000,13,24,0)",
           -767.607908885631)
    _close("=CUMIPMT(0.01,12,1200,1,12,1)",
           -66.7550068991292)
    _close("=CUMPRINC(0.01,12,1200,1,12,1)", -1200)
    # Bad rate/periods/type is #NUM! (Excel;
    # LibreOffice #VALUE!, verified).
    assert _value("=CUMIPMT(0,12,1200,1,12,0)") == "#NUM!"
    assert _value("=CUMIPMT(0.01,12,1200,1,12,2)") \
        == "#NUM!"
    assert _value("=CUMIPMT(0.01,12,1200,0,12,0)") \
        == "#NUM!"
    assert _value("=CUMIPMT(0.01,12,1200,6,3,0)") \
        == "#NUM!"
    _close("=ISPMT(0.1,1,3,8000000)", -533333.333333333)
    assert _value("=ISPMT(0.1,0,3,8000000)") == -800000
    assert _value("=ISPMT(0.1,3,3,8000000)") == 0


def test_ipmt_type1_first_period_has_no_interest():
    # Found while verifying CUMIPMT: the first type-1
    # payment falls at the period start (LibreOffice
    # verified); Sangam charged interest on it before.
    assert _value("=IPMT(0.01,1,12,1200,0,1)") == 0
    _close("=PPMT(0.01,1,12,1200,0,1)", -105.562917241594)
    _close("=IPMT(0.01,2,12,1200,0,1)", -10.9443708275841)
    assert _value("=IPMT(0.01,1,12,1200,0,0)") == -12


def test_pduration_rri():
    _close("=PDURATION(0.025,1000,2000)", 28.0710345259386)
    _close("=RRI(96,10000,11000)", 0.00099330737629133)
    _close("=RRI(96.9,10000,11000)", 0.000984077073249878)
    assert _value("=PDURATION(0,1000,2000)") == "#NUM!"
    assert _value("=PDURATION(0.025,-1000,2000)") == "#NUM!"
    assert _value("=RRI(0,10000,11000)") == "#NUM!"
    assert _value("=RRI(96,-10000,11000)") == "#NUM!"


def test_db_vdb():
    _close("=DB(1000000,100000,6,1,7)", 186083.333333333)
    _close("=DB(1000000,100000,6,2,7)", 259639.416666667)
    _close("=DB(1000000,100000,6,7,7)", 15845.0984738481)
    assert _value("=DB(1000000,100000,6,1)") == 319000
    assert _value("=DB(1000,0,5,1)") == 1000
    assert _value("=DB(1000,1000,5,1)") == 0
    assert _value("=DB(1000000,100000,6,8,7)") == "#NUM!"
    assert _value("=DB(1000000,100000,6,1,13)") == "#NUM!"
    _close("=VDB(2400,300,10*365,0,1)", 1.31506849315065)
    assert _value("=VDB(2400,300,10,0,1)") == 480
    assert _value("=VDB(2400,300,10,0,0.875,1.5)") == 315
    assert _value("=VDB(2400,300,10,0,10)") == 2100
    _close("=VDB(2400,300,10,9,10)", 22.1225472000001)
    # Switching to straight-line finishes at salvage;
    # refusing the switch leaves book value behind.
    _close("=VDB(1000,0,5,0,5,2,TRUE)", 922.24)
    assert _value("=VDB(1000,0,5,0,5,2,FALSE)") == 1000
    _close("=VDB(1000,100,5,2,3.5)", 187.2)
    assert _value("=VDB(1000,100,5,5,4)") == "#NUM!"
    assert _value("=VDB(1000,100,5,-1,2)") == "#NUM!"
    assert _value("=VDB(1000,100,5,0,5,0)") == "#NUM!"


def test_disc_intrate_received():
    # All five bases, read back from LibreOffice.
    for basis, expected in (
            (0, 0.0520714285714288), (1, 0.0521936619718313),
            (2, 0.0513380281690143), (3, 0.0520510563380284),
            (4, 0.0520714285714288)):
        _close("=DISC(DATE(2024,1,25),DATE(2024,6,15),"
               f"97.975,100,{basis})", expected)
    # Basis 0 keeps YEARFRAC's February quirk (181
    # counted days here, where DAYS360 counts 180).
    _close("=DISC(DATE(2023,2,28),DATE(2023,8,31),97,100,0)",
           0.0596685082872929)
    _close("=DISC(DATE(2023,2,28),DATE(2023,8,31),97,100,4)",
           0.0593406593406594)
    # Basis 1 across a year end divides by the
    # settlement year's length, not YEARFRAC's.
    _close("=INTRATE(DATE(2023,6,15),DATE(2024,6,15),"
           "100,105,1)", 0.0498633879781421)
    _close("=INTRATE(DATE(2024,2,15),DATE(2024,5,15),"
           "1000000,1014420,1)", 0.0586413333333337)
    _close("=RECEIVED(DATE(2024,2,15),DATE(2024,5,15),"
           "1000000,0.0575,1)", 1014342.13261276)
    # Basis 0 here counts 90/360; LibreOffice's
    # INTRATE/RECEIVED count 89 for this February span
    # (verified) while its DISC counts 90 — Sangam
    # keeps one documented B/DSM count for all three,
    # as DISC there does. Recorded in the batch record.
    _close("=RECEIVED(DATE(2024,2,15),DATE(2024,5,15),"
           "1000000,0.0575,0)", 1000000 / (1 - 0.0575 / 4))
    assert _value("=DISC(DATE(2024,6,15),DATE(2024,1,25),"
                  "97,100,1)") == "#NUM!"
    assert _value("=DISC(DATE(2024,1,25),DATE(2024,6,15),"
                  "97,100,5)") == "#NUM!"
    assert _value("=DISC(DATE(2024,1,25),DATE(2024,6,15),"
                  "-97,100,1)") == "#NUM!"


def test_tbill_family():
    # 31 Mar -> 1 Jun is 62 actual days and 62 by
    # LibreOffice's DAYS360+1 count, so both agree.
    assert _value("=TBILLPRICE(DATE(2024,3,31),"
                  "DATE(2024,6,1),0.09)") == 98.45
    _close("=TBILLYIELD(DATE(2024,3,31),DATE(2024,6,1),"
           "98.45)", 0.0914169629253423)
    _close("=TBILLEQ(DATE(2024,3,31),DATE(2024,6,1),"
           "0.0914)", 0.094151493565943)
    # Excel counts actual days: 15 Jan -> 15 Dec 2024
    # is 335 days (LibreOffice counts 331 there and
    # answers 91.725 — recorded, Excel wins).
    assert _value("=TBILLPRICE(DATE(2024,1,15),"
                  "DATE(2024,12,15),0.09)") == 91.625
    assert _value("=TBILLPRICE(DATE(2024,6,1),"
                  "DATE(2024,3,31),0.09)") == "#NUM!"
    assert _value("=TBILLPRICE(DATE(2024,1,15),"
                  "DATE(2025,2,15),0.09)") == "#NUM!"
    assert _value("=TBILLPRICE(DATE(2024,1,15),"
                  "DATE(2024,6,15),0)") == "#NUM!"
    assert _value("=TBILLYIELD(DATE(2024,1,15),"
                  "DATE(2024,6,15),0)") == "#NUM!"


# ------------------------------------------------ file spelling
def _file_wb():
    return _book([
        "=SKEW(A1:A8)", "=SKEW.P(A1:A8)", "=KURT(A1:A8)",
        "=PERCENTRANK.INC(A1:A8,6)",
        "=PERCENTRANK.EXC(A1:A8,6)",
        "=PDURATION(0.025,1000,2000)",
        "=RRI(96,10000,11000)", "=DOLLARDE(1.02,16)",
        "=CUMIPMT(0.01,12,1200,1,12,1)",
        "=DB(1000000,100000,6,1,7)",
        "=VDB(1000,0,5,0,5,2,FALSE)",
        "=DISC(DATE(2024,1,25),DATE(2024,6,15),"
        "97.975,100,1)",
        "=TBILLPRICE(DATE(2024,3,31),DATE(2024,6,1),0.09)",
        "=TRIMMEAN(A1:A8,0.25)"])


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
    # tail rides bare and calculates there.
    for spelled in ("_xlfn.SKEW.P(", "_xlfn.PERCENTRANK.INC(",
                    "_xlfn.PERCENTRANK.EXC(",
                    "_xlfn.PDURATION(", "_xlfn.RRI(",
                    "SKEW(", "KURT(", "DOLLARDE(",
                    "CUMIPMT(", "DB(", "VDB(", "DISC(",
                    "TBILLPRICE(", "TRIMMEAN("):
        assert spelled in text, spelled
    assert "_xlfn.SKEW(" not in text
    assert "_xlfn.DISC" not in text
    values = evaluate_workbook(import_xlsx(data))[0]
    assert math.isclose(values["E1"], 0.8184875533568)
    assert values["E2"] == 0.65625
    assert values["E4"] == 0.786
    assert math.isclose(values["E6"], 28.0710345259386)
    assert values["E8"] == 1.125
    assert values["E11"] == 1000
    assert values["E13"] == 98.45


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
    # PERCENTRANK.INC/.EXC under COM.MICROSOFT., SKEW.P
    # as native SKEWP, PDURATION/RRI and the classic
    # tail bare.
    for spelled in ("COM.MICROSOFT.PERCENTRANK.INC(",
                    "COM.MICROSOFT.PERCENTRANK.EXC(",
                    "SKEWP(", "PDURATION(", "RRI(",
                    "SKEW(", "DOLLARDE(", "TBILLPRICE("):
        assert spelled in content, spelled
    assert "COM.MICROSOFT.SKEW" not in content
    values = evaluate_workbook(import_ods(data))[0]
    assert math.isclose(values["E1"], 0.8184875533568)
    assert values["E2"] == 0.65625
    assert values["E4"] == 0.786
    assert values["E5"] == 0.722
    assert math.isclose(values["E6"], 28.0710345259386)
    assert values["E13"] == 98.45


def test_defined_name_cannot_shadow_new_functions():
    from backend.spreadsheet import defined_name_from_spec
    for name in ("SKEW", "KURT", "TRIMMEAN", "DOLLARDE",
                 "CUMIPMT", "PDURATION", "RRI", "DB",
                 "VDB", "DISC", "TBILLPRICE"):
        result = defined_name_from_spec(
            {"name": name, "ref": "Data!$A$1"},
            [], ["Data"])
        assert "entry" not in result, name
        assert "formula word" in result["error"], name


def test_existing_defined_name_keeps_its_meaning():
    from backend.spreadsheet import evaluate_workbook
    wb = _book(["=Skew(5)", "=Disc(5)"])
    wb["names"] = [
        {"name": "Skew", "ref": "LAMBDA(n,n+1000)"},
        {"name": "Disc", "ref": "LAMBDA(n,n+2000)"}]
    # As with the P36-P38 families, an existing defined
    # name keeps its meaning over the new function.
    values = evaluate_workbook(wb)[0]
    assert values["E1"] == 1005
    assert values["E2"] == 2005


# ------------------------------------------------------- JS mirror
def test_js_mirror_p39_family():
    script = """
import * as C from './mainfiles/frontend/js/features/create/spreadsheet_core.js';
const wb = JSON.parse(process.argv[1]);
const book = C.normalizeWorkbook(wb);
console.log(JSON.stringify(C.evaluateWorkbook(book)[0]));
"""
    formulas = [
        "=SKEW(A1:A8)", "=SKEW.P(A1:A8)", "=KURT(A1:A8)",
        "=AVEDEV(A1:A8)", "=DEVSQ(A1:A8)",
        "=TRIMMEAN(A1:A8,0.25)",
        "=PERCENTRANK.INC(A1:A8,6)",
        "=PERCENTRANK.EXC(A1:A8,6)",
        "=PERCENTRANK.INC(A1:A8,10)",
        "=DOLLARDE(1.02,16)", "=DOLLARFR(1.125,16)",
        "=FVSCHEDULE(1000,D1:D3)",
        "=CUMIPMT(0.1/12,360,125000,13,24,0)",
        "=CUMIPMT(0.01,12,1200,1,12,1)",
        "=IPMT(0.01,1,12,1200,0,1)",
        "=ISPMT(0.1,1,3,8000000)",
        "=PDURATION(0.025,1000,2000)",
        "=RRI(96,10000,11000)",
        "=DB(1000000,100000,6,7,7)",
        "=VDB(1000,0,5,0,5,2,TRUE)",
        "=VDB(1000,100,5,2,3.5)",
        "=DISC(DATE(2024,1,25),DATE(2024,6,15),"
        "97.975,100,1)",
        "=INTRATE(DATE(2023,6,15),DATE(2024,6,15),"
        "100,105,1)",
        "=TBILLPRICE(DATE(2024,3,31),DATE(2024,6,1),0.09)",
        "=TBILLEQ(DATE(2024,3,31),DATE(2024,6,1),0.0914)",
        "=SKEW(5,5,5)", "=TRIMMEAN(A1:A8,1)"]
    result = subprocess.run(
        ["node", "--input-type=module", "-e", script,
         json.dumps(_book(formulas))],
        check=False, cwd=_ROOT, capture_output=True,
        text=True, timeout=60)
    assert result.returncode == 0, result.stderr
    values = json.loads(result.stdout)
    expected = [
        0.8184875533568, 0.65625, 0.940625, 1.5, 32,
        4.83333333333333, 0.786, 0.722, "#N/A", 1.125,
        1.02, 1330.89, -12395.9656424464,
        -66.7550068991292, 0, -533333.333333333,
        28.0710345259386, 0.00099330737629133,
        15845.0984738481, 922.24, 187.2,
        0.0521936619718313, 0.0498633879781421, 98.45,
        0.094151493565943, "#DIV/0!", "#NUM!"]
    for i, want in enumerate(expected, 1):
        got = values[f"E{i}"]
        if isinstance(want, float):
            assert math.isclose(got, want, rel_tol=1e-12), \
                (i, got, want)
        else:
            assert got == want, (i, got, want)
