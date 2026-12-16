"""P38-OFFICE: the Phase 37 recorded office leftovers close.

The A-variants (AVERAGEA/MAXA/MINA/STDEVA/STDEVPA/VARA/
VARPA — text and booleans count, empty cells do not),
MIRR/EFFECT (plus NOMINAL, EFFECT's inverse, found while
hunting one more genuine gap), DAYS360 (US/NASD and
European), and omitted middle arguments generally
(``TEXTSPLIT(text,,";")``, ``SUM(1,,2)``) in both engines.

Expected values verified against LibreOffice 24.2.7.2
conversions. Where Excel and LibreOffice differ on error
codes (MIRR with no sign change, EFFECT/NOMINAL bad
rates: LibreOffice Err:502) Excel wins: #DIV/0! / #NUM!.
All seven A-variants, MIRR/EFFECT/NOMINAL and DAYS360
are old enough to ride bare in XLSX and ODS (verified:
LibreOffice calculates them there); omitted arguments
ride as ``,,`` in XLSX and ``;;`` in ODS.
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
    # A1:A7 mixes number/text/TRUE/FALSE/empty/leading-zero
    # text ("05" stays text, P23) / number, the A-variant
    # reading: 10, 0, 1, 0, skipped, 0, 20.
    return {"A1": {"v": "10"}, "A2": {"v": "apple"},
            "A3": {"v": "TRUE"}, "A4": {"v": "FALSE"},
            "A6": {"v": "05"}, "A7": {"v": "20"},
            "A8": {"v": "2024-01-15"},
            "B1": {"v": "-1000"}, "B2": {"v": "300"},
            "B3": {"v": "400"}, "B4": {"v": "500"}}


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


def _values(formula):
    from backend.spreadsheet import evaluate_workbook
    return evaluate_workbook(_book([formula]))[0]


def _close(formula, expected):
    result = _value(formula)
    assert isinstance(result, (int, float)) \
        and not isinstance(result, bool), (formula, result)
    assert math.isclose(result, expected, rel_tol=1e-12), \
        (formula, result, expected)


# ------------------------------------------------ A-variants
def test_averagea_maxa_mina_count_text_and_booleans():
    # Verified in LibreOffice: 31/6, text (numeric text
    # included) counts 0, TRUE 1, FALSE 0, empty skipped.
    _close("=AVERAGEA(A1:A7)", 31 / 6)
    assert _value("=MAXA(A1:A7)") == 20
    assert _value("=MINA(A1:A7)") == 0
    _close('=AVERAGEA(10,"apple",TRUE,FALSE)', 2.75)
    assert _value('=MAXA(-5,"apple")') == 0
    assert _value('=MINA(5,"apple")') == 0
    assert _value('=MAXA("5")') == 0
    _close('=AVERAGEA("",5)', 2.5)
    # A date counts as its Excel serial.
    assert _value("=MAXA(A8:A8)") == 45306
    _close("=AVERAGEA(A8:A8)", 45306)
    # Only empty cells: AVERAGEA refuses, MAXA/MINA read 0.
    assert _value("=AVERAGEA(A5:A5)") == "#DIV/0!"
    assert _value("=MAXA(A5:A5)") == 0
    assert _value("=MINA(A5:A5)") == 0
    assert _value("=AVERAGEA()") == "#VALUE!"


def test_stdeva_vara_family():
    _close("=STDEVA(A1:A7)", 8.256310717667223)
    _close("=STDEVPA(A1:A7)", 7.536946036396675)
    _close("=VARA(A1:A7)", 68.16666666666666)
    _close("=VARPA(A1:A7)", 56.80555555555555)
    _close('=STDEVA("5",TRUE,"x")', 0.5773502691896257)
    assert _value("=VARA(TRUE,\"x\",5)") == 7
    # Sample forms need two values, population forms one.
    assert _value("=STDEVA(5)") == "#DIV/0!"
    assert _value("=VARA(5)") == "#DIV/0!"
    assert _value("=STDEVPA(5)") == 0
    assert _value("=VARPA(5)") == 0


# ------------------------------------------------ financial
def test_mirr():
    _close("=MIRR(B1:B4,0.1,0.12)", 0.09815669244631553)
    _close("=MIRR(B1:B4,0,0)", 0.06265856918261115)
    # No sign change is #DIV/0! (Excel; LibreOffice Err:502).
    assert _value("=MIRR(B2:B4,0.1,0.1)") == "#DIV/0!"
    assert _value("=MIRR(B1:B4,0.1,-1)") == "#NUM!"
    assert _value("=MIRR(B1:B4,-1,0.1)") == "#NUM!"
    assert _value("=MIRR(B1:B4,0.1)") == "#VALUE!"


def test_effect_and_nominal():
    _close("=EFFECT(0.12,12)", 0.12682503013196977)
    _close("=EFFECT(0.12,1)", 0.12)
    assert _value("=EFFECT(0,12)") == 0
    # Periods truncate (verified in LibreOffice).
    _close("=EFFECT(0.12,2.9)", 0.1236)
    assert _value("=EFFECT(-0.1,12)") == "#NUM!"
    assert _value("=EFFECT(0.12,0)") == "#NUM!"
    _close("=NOMINAL(0.12682503013196972,12)", 0.12)
    _close("=NOMINAL(EFFECT(0.09,4),4)", 0.09)
    assert _value("=NOMINAL(0,12)") == "#NUM!"
    assert _value("=NOMINAL(-0.1,12)") == "#NUM!"
    assert _value("=NOMINAL(0.12,0)") == "#NUM!"


# ------------------------------------------------ DAYS360
def test_days360_us_and_european():
    # Every value read back from LibreOffice 24.2.7.2.
    assert _value("=DAYS360(DATE(2024,1,31),"
                  "DATE(2024,2,29))") == 29
    # February's last day start counts as the 30th, so the
    # 31st end counts as the 30th too: 30 here, even
    # though YEARFRAC basis 0 counts 31 (its own quirk).
    assert _value("=DAYS360(DATE(2023,2,28),"
                  "DATE(2023,3,31))") == 30
    assert _value("=DAYS360(DATE(2023,2,28),"
                  "DATE(2023,3,31),TRUE)") == 32
    assert _value("=DAYS360(DATE(2024,2,29),"
                  "DATE(2024,3,30))") == 30
    assert _value("=DAYS360(DATE(2024,2,29),"
                  "DATE(2024,3,30),TRUE)") == 31
    assert _value("=DAYS360(DATE(2023,2,28),"
                  "DATE(2024,2,29))") == 359
    assert _value("=DAYS360(DATE(2023,2,28),"
                  "DATE(2024,2,29),TRUE)") == 361
    assert _value("=DAYS360(DATE(2024,1,29),"
                  "DATE(2024,3,31))") == 62
    assert _value("=DAYS360(DATE(2024,1,29),"
                  "DATE(2024,3,31),TRUE)") == 61
    assert _value("=DAYS360(DATE(2024,1,15),"
                  "DATE(2025,1,15))") == 360
    # Reversed dates answer negative; no swapping, and a
    # February-last same day reads -2 US / 0 European,
    # exactly as LibreOffice answers.
    assert _value("=DAYS360(DATE(2024,3,31),"
                  "DATE(2024,1,31))") == -60
    assert _value("=DAYS360(DATE(2023,2,28),"
                  "DATE(2023,2,28))") == -2
    assert _value("=DAYS360(DATE(2023,2,28),"
                  "DATE(2023,2,28),TRUE)") == 0
    assert _value("=DAYS360(DATE(2024,1,1))") == "#VALUE!"


# ------------------------------------------------ omitted args
def test_omitted_middle_arguments():
    # The recorded case: a row-only TEXTSPLIT.
    values = _values('=TEXTSPLIT("a;b",, ";")'.replace(" ", ""))
    assert [values["E1"], values["E2"]] == ["a", "b"]
    values = _values('=TEXTSPLIT("a;b",, ";",TRUE)'
                     .replace(" ", ""))
    assert [values["E1"], values["E2"]] == ["a", "b"]
    # An omitted argument reads 0 / FALSE / "" and counts
    # in aggregates (verified in LibreOffice).
    assert _value("=IF(TRUE,,5)") == 0
    assert _value("=IF(FALSE,1,)") == 0
    assert _value("=IF(,,5)") == 5
    assert _value("=SUM(1,,2)") == 3
    _close("=AVERAGE(1,,3)", 4 / 3)
    _close("=AVERAGEA(1,,3)", 4 / 3)
    assert _value("=COUNT(1,,3)") == 3
    assert _value("=COUNTA(1,,3)") == 3
    assert _value("=AND(TRUE,,TRUE)") is False
    assert _value("=OR(FALSE,,TRUE)") is True
    assert _value("=ROUND(1.5,)") == 2
    assert _value('=LEFT("abc",)') == ""
    assert _value('=CONCAT("a",,"b")') == "ab"
    assert _value("=XLOOKUP(10,A1:A7,A1:A7,,0)") == 10
    assert _value("=VLOOKUP(10,A1:A7,,FALSE)") == "#VALUE!"
    assert _value("=LET(x,,x+1)") == 1
    _close("=MIRR(B1:B4,,0.12)", 0.09815669244631553)
    # Arity still counts the omitted slot.
    assert _value("=IF(TRUE,1,,)") == "#VALUE!"
    assert _value("=SUM(,)") == 0


def test_omitted_lambda_argument_is_omitted():
    formula = ("=LET(f,LAMBDA(x,[y],[z],"
               "IF(ISOMITTED(y),x+z,x+y+z)),f(1,,3))")
    assert _value(formula) == 4
    formula = ("=LET(f,LAMBDA(x,[y],[z],"
               "IF(ISOMITTED(y),x+z,x+y+z)),f(1,2,3))")
    assert _value(formula) == 6


# ------------------------------------------------ file spelling
def _file_wb():
    return _book([
        "=AVERAGEA(A1:A7)", "=MAXA(A1:A7)", "=STDEVA(A1:A7)",
        "=VARPA(A1:A7)", "=MIRR(B1:B4,0.1,0.12)",
        "=EFFECT(0.12,12)", "=NOMINAL(0.12,12)",
        "=DAYS360(DATE(2023,2,28),DATE(2023,3,31))",
        "=SUM(1,,2)", "=IF(TRUE,,5)"])


def test_xlsx_bare_spelling_and_round_trip():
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
    # Old functions ride bare — no _xlfn. prefix (verified:
    # LibreOffice calculates them bare) — and the omitted
    # argument rides as ,, exactly as written.
    for spelled in ("AVERAGEA(", "MAXA(", "STDEVA(",
                    "VARPA(", "MIRR(", "EFFECT(",
                    "NOMINAL(", "DAYS360(", "SUM(1,,2)"):
        assert spelled in text, spelled
    assert "_xlfn.AVERAGEA" not in text
    assert "_xlfn.MIRR" not in text
    values = evaluate_workbook(import_xlsx(data))[0]
    _close_values = values["E1"]
    assert math.isclose(_close_values, 31 / 6)
    assert values["E2"] == 20
    assert math.isclose(values["E5"], 0.09815669244631553)
    assert values["E8"] == 30
    assert values["E9"] == 3
    assert values["E10"] == 0


def test_ods_bare_spelling_and_round_trip():
    from backend.spreadsheet import (
        evaluate_workbook,
        export_ods,
        import_ods,
    )
    data, _note = export_ods(_file_wb())
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        content = archive.read("content.xml").decode()
    for spelled in ("AVERAGEA(", "MAXA(", "STDEVA(",
                    "MIRR(", "EFFECT(", "NOMINAL(",
                    "DAYS360(", "SUM(1;;2)"):
        assert spelled in content, spelled
    assert "COM.MICROSOFT.AVERAGEA" not in content
    values = evaluate_workbook(import_ods(data))[0]
    assert math.isclose(values["E1"], 31 / 6)
    assert values["E2"] == 20
    assert math.isclose(values["E5"], 0.09815669244631553)
    assert values["E8"] == 30
    assert values["E9"] == 3
    assert values["E10"] == 0


def test_defined_name_cannot_shadow_new_functions():
    from backend.spreadsheet import defined_name_from_spec
    for name in ("AVERAGEA", "STDEVA", "MIRR", "EFFECT",
                 "NOMINAL", "DAYS360"):
        result = defined_name_from_spec(
            {"name": name, "ref": "Data!$B$1"},
            [], ["Data"])
        assert "entry" not in result, name
        assert "formula word" in result["error"], name


def test_existing_defined_name_keeps_its_meaning():
    from backend.spreadsheet import evaluate_workbook
    wb = _book(["=Mirr(5)"])
    wb["names"] = [{"name": "Mirr",
                    "ref": "LAMBDA(n,n+1000)"}]
    # As with the P36/P37 families, an existing defined
    # name keeps its meaning over the new function.
    values = evaluate_workbook(wb)[0]
    assert values["E1"] == 1005


# ------------------------------------------------------- JS mirror
def test_js_mirror_p38_family():
    script = """
import * as C from './mainfiles/frontend/js/features/create/spreadsheet_core.js';
const wb = JSON.parse(process.argv[1]);
const book = C.normalizeWorkbook(wb);
console.log(JSON.stringify(C.evaluateWorkbook(book)[0]));
"""
    formulas = [
        "=AVERAGEA(A1:A7)", "=MAXA(A1:A7)", "=MINA(A1:A7)",
        "=STDEVA(A1:A7)", "=STDEVPA(A1:A7)", "=VARA(A1:A7)",
        "=VARPA(A1:A7)", "=MAXA(A8:A8)",
        "=MIRR(B1:B4,0.1,0.12)", "=EFFECT(0.12,12)",
        "=NOMINAL(0.12682503013196972,12)",
        "=DAYS360(DATE(2023,2,28),DATE(2023,3,31))",
        "=DAYS360(DATE(2023,2,28),DATE(2023,3,31),TRUE)",
        "=IF(TRUE,,5)", "=SUM(1,,2)", "=AVERAGE(1,,3)",
        "=COUNT(1,,3)", "=AND(TRUE,,TRUE)",
        '=LEFT("abc",)', "=XLOOKUP(10,A1:A7,A1:A7,,0)",
        "=MIRR(B2:B4,0.1,0.1)", "=EFFECT(-0.1,12)",
        "=LET(f,LAMBDA(x,[y],[z],"
        "IF(ISOMITTED(y),x+z,x+y+z)),f(1,,3))"]
    wb = _book(formulas, extra={
        "G1": {"v": '=TEXTSPLIT("a;b",, ";")'.replace(" ", "")}})
    result = subprocess.run(
        ["node", "--input-type=module", "-e", script,
         json.dumps(wb)],
        check=False, cwd=_ROOT, capture_output=True,
        text=True, timeout=60)
    assert result.returncode == 0, result.stderr
    values = json.loads(result.stdout)
    expected = [
        31 / 6, 20, 0, 8.256310717667223, 7.536946036396675,
        68.16666666666666, 56.80555555555555, 45306,
        0.09815669244631553, 0.12682503013196977, 0.12,
        30, 32, 0, 3, 4 / 3, 3, False, "", 10,
        "#DIV/0!", "#NUM!", 4]
    for i, want in enumerate(expected, 1):
        got = values[f"E{i}"]
        if isinstance(want, float):
            assert math.isclose(got, want, rel_tol=1e-12), \
                (i, got, want)
        else:
            assert got == want, (i, got, want)
    assert [values["G1"], values["G2"]] == ["a", "b"]
