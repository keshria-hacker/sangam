"""P51-OFFICE: the recorded pure-local tail closes.

CONCATENATE, PEARSON, GAUSS, PHI, EUROCONVERT,
NUMBERSTRING and the FORECAST.ETS family (FORECAST.ETS,
FORECAST.ETS.CONFINT, FORECAST.ETS.SEASONALITY,
FORECAST.ETS.STAT) — the ten names P50 recorded as
honest gaps. Ten functions in both engines
(KNOWN_FUNCTIONS 492 -> 502); after this batch the only
Excel names left unbuilt are CELL/INFO (deliberately
#NAME?, P48 record) and the service-/pivot-bound set.

Spellings verified against LibreOffice 24.2.7.2:
CONCATENATE/PEARSON/EUROCONVERT ride bare in XLSX and
ODS and calculate there; GAUSS/PHI ride _xlfn. in XLSX
(bare reads #NAME?) and bare in ODS, calculating in
both; the ETS four ride _xlfn. in XLSX and
COM.MICROSOFT. in ODS, calculating in both;
NUMBERSTRING rides _xlfn. in XLSX and ODS, preserved
there and read #NAME? by LibreOffice, so the ODS
export note names it. ETS semantics follow Microsoft's
documented arguments and errors; the model is AAA
exponential smoothing (additive error, trend and
seasonality) with parameters fitted to the entered
series — Sangam's own fit, stated plainly, so a fitted
number can differ in the last digits from Excel's.
"""
from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import zipfile
from pathlib import Path

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _book(formula, extra=None):
    cells = {
        # A: timeline 1..16, B: period-4 seasonal series,
        # C: plain rising series, D: text.
        **{f"A{i}": {"v": str(i)} for i in range(1, 17)},
        **{f"B{i}": {"v": str(v)} for i, v in enumerate(
            [20, 30, 25, 35, 22, 32, 27, 37,
             24, 34, 29, 39, 26, 36, 31, 41], 1)},
        **{f"C{i}": {"v": str(v)} for i, v in enumerate(
            [10, 12, 13, 15, 16, 18, 19, 21,
             22, 24, 25, 27], 1)},
        "D1": {"v": "North"}, "D2": {"v": "Q1"},
        "K1": {"v": formula},
    }
    if extra:
        cells.update(extra)
    return {"sangam_sheet": 1, "sheets": [
        {"name": "Data", "cells": cells}]}


def _value(formula, extra=None):
    from backend.spreadsheet import evaluate_workbook
    return evaluate_workbook(_book(formula, extra))[0].get("K1")


def _close(formula, want, tol=1e-9, extra=None):
    got = _value(formula, extra)
    assert isinstance(got, (int, float)), (formula, got)
    assert abs(got - want) < tol, (formula, got, want)


# ------------------------------------------------------- CONCATENATE
def test_concatenate_legacy_scalar_join():
    assert _value('=CONCATENATE("a",1,"b")') == "a1b"
    assert _value("=CONCATENATE(D1,\"-\",D2)") == "North-Q1"
    assert _value("=CONCATENATE(TRUE,1.5)") == "TRUE1.5"
    assert _value('=CONCATENATE("x")') == "x"
    # The legacy function never flattens a range (that is
    # CONCAT); a multi-cell argument is #VALUE!, verified
    # in LibreOffice.
    assert _value("=CONCATENATE(A1:A3)") == "#VALUE!"
    assert _value("=CONCATENATE()") == "#VALUE!"
    assert _value('=CONCATENATE("a",1/0)') == "#DIV/0!"


# ------------------------------------------------------------- PEARSON
def test_pearson_is_the_correlation():
    _close("=PEARSON(C1:C12,A1:A12)", 0.998876638548997)
    assert _value("=PEARSON(A1:A3,A1:A3)") == 1
    assert _value("=PEARSON(A1:A2,A1:A3)") == "#N/A"
    # A constant side has no correlation to report.
    extra = {f"E{i}": {"v": "7"} for i in range(1, 4)}
    assert _value("=PEARSON(E1:E3,A1:A3)",
                  extra) == "#DIV/0!"
    assert _value("=PEARSON(A1:A3)") == "#VALUE!"


# ------------------------------------------------------------ GAUSS/PHI
def test_gauss_and_phi_standard_normal():
    _close("=GAUSS(1)", 0.341344746068543)
    _close("=GAUSS(0)", 0.0)
    _close("=GAUSS(-1)", -0.341344746068543)
    _close("=PHI(0)", 0.398942280401433)
    _close("=PHI(1)", 0.241970724519143)
    assert _value('=GAUSS("x")') == "#VALUE!"
    assert _value("=PHI(1,2)") == "#VALUE!"
    assert _value("=GAUSS()") == "#VALUE!"


# ----------------------------------------------------------- EUROCONVERT
def test_euroconvert_fixed_rates_and_rounding():
    # Values verified in LibreOffice 24.2.7.2.
    assert _value('=EUROCONVERT(100,"DEM","EUR")') == 51.13
    assert _value('=EUROCONVERT(100,"EUR","DEM")') == 195.58
    assert _value('=EUROCONVERT(100,"DEM","FRF")') == 335.39
    _close('=EUROCONVERT(100,"DEM","FRF",TRUE)',
           335.385488513828, 1e-9)
    # Zero-decimal targets round to whole units.
    assert _value('=EUROCONVERT(1,"EUR","ITL")') == 1936
    assert _value('=EUROCONVERT(100,"EUR","ESP")') == 16639
    assert _value('=EUROCONVERT(100,"EUR","BEF")') == 4034
    assert _value('=EUROCONVERT(100,"HRK","EUR")') == 13.27
    assert _value('=EUROCONVERT(100,"dem","eur")') == 51.13
    # Same currency comes back unrounded, as entered.
    assert _value('=EUROCONVERT(123.456,"DEM","DEM")') \
        == 123.456
    # Triangulation rounds the euro leg first.
    assert _value('=EUROCONVERT(100,"DEM","FRF",FALSE,3)') \
        == 335.38
    assert _value('=EUROCONVERT(100,"XXX","EUR")') \
        == "#VALUE!"
    assert _value('=EUROCONVERT(100,"DEM","FRF",FALSE,2)') \
        == "#VALUE!"
    assert _value('=EUROCONVERT(100,"EUR")') == "#VALUE!"


# ---------------------------------------------------------- NUMBERSTRING
def test_numberstring_chinese_forms():
    assert _value("=NUMBERSTRING(123,1)") == "一百二十三"
    assert _value("=NUMBERSTRING(123,2)") == "壹佰贰拾叁"
    assert _value("=NUMBERSTRING(123,3)") == "一二三"
    assert _value("=NUMBERSTRING(10,1)") == "十"
    assert _value("=NUMBERSTRING(101,1)") == "一百零一"
    assert _value("=NUMBERSTRING(10001,1)") == "一万零一"
    assert _value("=NUMBERSTRING(123456789,1)") == \
        "一亿二千三百四十五万六千七百八十九"
    assert _value("=NUMBERSTRING(0,1)") == "零"
    assert _value("=NUMBERSTRING(-5,1)") == "负五"
    assert _value("=NUMBERSTRING(1.5,1)") == "一点五"
    assert _value("=NUMBERSTRING(123,4)") == "#VALUE!"
    assert _value("=NUMBERSTRING(123)") == "#VALUE!"


# --------------------------------------------------------- FORECAST.ETS
def test_forecast_ets_seasonal_series():
    # A clean period-4 series forecasts its pattern
    # (LibreOffice: 28, 38; seasonality 4).
    _close("=FORECAST.ETS(17,B1:B16,A1:A16)", 28, 0.5)
    _close("=FORECAST.ETS(18,B1:B16,A1:A16)", 38, 0.5)
    assert _value(
        "=FORECAST.ETS.SEASONALITY(B1:B16,A1:A16)") == 4
    _close("=FORECAST.ETS(17,B1:B16,A1:A16,4)", 28, 0.5)
    # Seasonality 0 fits trend only and lands far off
    # the pattern (LibreOffice reads 42.4 there; the
    # fitted trend differs by engine, the miss does
    # not).
    trend_only = _value("=FORECAST.ETS(17,B1:B16,A1:A16,0)")
    assert trend_only > 35, trend_only
    assert _value("=FORECAST.ETS.STAT(B1:B16,A1:A16,8)") == 1
    # A clean fit has a near-zero confidence radius.
    radius = _value("=FORECAST.ETS.CONFINT(17,B1:B16,A1:A16)")
    assert isinstance(radius, (int, float)) and radius < 1


def test_forecast_ets_plain_series_and_stats():
    # Alternating steps: LibreOffice forecasts 28, 30
    # and detects seasonality 2.
    _close("=FORECAST.ETS(13,C1:C12,A1:A12)", 28, 0.5)
    _close("=FORECAST.ETS(14,C1:C12,A1:A12)", 30, 0.5)
    assert _value(
        "=FORECAST.ETS.SEASONALITY(C1:C12,A1:A12)") == 2
    for stat in range(1, 9):
        got = _value(
            f"=FORECAST.ETS.STAT(C1:C12,A1:A12,{stat})")
        assert isinstance(got, (int, float)), (stat, got)
    # Smoothing parameters stay inside [0, 1].
    for stat in (1, 2, 3):
        got = _value(
            f"=FORECAST.ETS.STAT(C1:C12,A1:A12,{stat})")
        assert 0 <= got <= 1, (stat, got)
    assert _value("=FORECAST.ETS.STAT(C1:C12,A1:A12,8)") == 1
    # A wider confidence level widens the radius.
    narrow = _value(
        "=FORECAST.ETS.CONFINT(17,B1:B16,A1:A16,0.5,0)")
    wide = _value(
        "=FORECAST.ETS.CONFINT(17,B1:B16,A1:A16,0.99,0)")
    assert 0 <= narrow < wide


def test_forecast_ets_duplicates_gaps_and_months():
    extra = {}
    # Duplicates at t=2 average; t=4 is missing and
    # interpolates; the line forecasts 90 (LibreOffice).
    for i, (t, v) in enumerate(
            [(1, 10), (2, 20), (2, 40), (3, 30),
             (5, 50), (6, 60), (7, 70), (8, 80)], 1):
        extra[f"E{i}"] = {"v": str(t)}
        extra[f"F{i}"] = {"v": str(v)}
    _close("=FORECAST.ETS(9,F1:F8,E1:E8,0)", 90, 1.0, extra)
    # Monthly dates are a monthly step (LibreOffice:
    # seasonality 3, step 1, forecast 240).
    for i in range(12):
        extra[f"G{i + 1}"] = {
            "v": f"2025-{i + 1:02d}-01"}
        extra[f"H{i + 1}"] = {
            "v": str(100 + 10 * i + (20 if i % 3 == 0
                                      else 0))}
    assert _value(
        "=FORECAST.ETS.SEASONALITY(H1:H12,G1:G12)",
        extra) == 3
    assert _value(
        "=FORECAST.ETS.STAT(H1:H12,G1:G12,8)", extra) == 1
    _close("=FORECAST.ETS(DATE(2026,1,1),H1:H12,G1:G12)",
           240, 2.0, extra)


def test_forecast_ets_honest_errors():
    cases = {
        # Target inside the history: Excel #NUM!.
        "=FORECAST.ETS(10,B1:B16,A1:A16)": "#NUM!",
        # Different sizes: Excel #N/A.
        "=FORECAST.ETS(17,B1:B15,A1:A16)": "#N/A",
        "=FORECAST.ETS(17,B1:B16,A1:A16,-1)": "#NUM!",
        "=FORECAST.ETS(17,B1:B16,A1:A16,99999)": "#NUM!",
        "=FORECAST.ETS(17,B1:B16,A1:A16,16)": "#VALUE!",
        "=FORECAST.ETS(17,B1:B16,A1:A16,1,2)": "#VALUE!",
        "=FORECAST.ETS(17,B1:B16,A1:A16,1,1,9)": "#VALUE!",
        "=FORECAST.ETS.CONFINT(17,B1:B16,A1:A16,1.5)":
            "#NUM!",
        "=FORECAST.ETS.STAT(B1:B16,A1:A16,9)": "#NUM!",
        "=FORECAST.ETS(17,B1:B16)": "#VALUE!",
        "=FORECAST.ETS.SEASONALITY(B1:B16)": "#VALUE!",
    }
    for formula, want in cases.items():
        assert _value(formula) == want, formula


# --------------------------------------------------------- file spelling
def _file_wb():
    cells = dict(_book("=FORECAST.ETS(17,B1:B16,A1:A16)")
                 ["sheets"][0]["cells"])
    cells["K3"] = {"v": "=FORECAST.ETS.CONFINT(17,B1:B16,A1:A16)"}
    cells["K4"] = {"v": "=FORECAST.ETS.SEASONALITY(B1:B16,A1:A16)"}
    cells["K5"] = {"v": "=FORECAST.ETS.STAT(B1:B16,A1:A16,8)"}
    cells["K6"] = {"v": "=GAUSS(1)"}
    cells["K7"] = {"v": "=PHI(0)"}
    cells["K8"] = {"v": '=CONCATENATE("a",1)'}
    cells["K9"] = {"v": "=PEARSON(C1:C12,A1:A12)"}
    cells["K10"] = {"v": '=EUROCONVERT(100,"DEM","EUR")'}
    cells["K11"] = {"v": "=NUMBERSTRING(123,1)"}
    return {"sangam_sheet": 1,
            "sheets": [{"name": "Data", "cells": cells}]}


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
    # Excel 2013/2016 names ride _xlfn. (LibreOffice
    # calculates them there, NUMBERSTRING preserved —
    # verified); the legacy three ride bare.
    for name in ("FORECAST.ETS", "FORECAST.ETS.CONFINT",
                 "FORECAST.ETS.SEASONALITY",
                 "FORECAST.ETS.STAT", "GAUSS", "PHI",
                 "NUMBERSTRING"):
        assert f"_xlfn.{name}" in text, name
    for name in ("CONCATENATE", "PEARSON", "EUROCONVERT"):
        assert f"_xlfn.{name}" not in text, name
        assert f"{name}(" in text, name
    values = evaluate_workbook(import_xlsx(data))[0]
    assert abs(values["K1"] - 28) < 0.5
    assert values["K4"] == 4
    assert values["K8"] == "a1"
    assert values["K10"] == 51.13
    assert values["K11"] == "一百二十三"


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
    # ETS rides COM.MICROSOFT. and calculates in
    # LibreOffice; GAUSS/PHI and the legacy three ride
    # bare and calculate; NUMBERSTRING rides _xlfn.,
    # preserved and read #NAME? there (verified), so
    # the export note names it.
    for name in ("FORECAST.ETS", "FORECAST.ETS.CONFINT",
                 "FORECAST.ETS.SEASONALITY",
                 "FORECAST.ETS.STAT"):
        assert f"COM.MICROSOFT.{name}" in content, name
    assert "_xlfn.NUMBERSTRING" in content
    for name in ("GAUSS", "PHI", "CONCATENATE",
                 "PEARSON", "EUROCONVERT"):
        assert f"COM.MICROSOFT.{name}" not in content, name
        assert f"{name}(" in content, name
    notes = export_notes(wb, "ods")
    assert any("NUMBERSTRING" in note for note in notes), notes
    values = evaluate_workbook(import_ods(data))[0]
    assert abs(values["K1"] - 28) < 0.5
    assert values["K4"] == 4
    assert values["K11"] == "一百二十三"


def test_defined_name_cannot_shadow_new_functions():
    from backend.spreadsheet import defined_name_from_spec
    for name in ("CONCATENATE", "PEARSON", "GAUSS",
                 "PHI", "EUROCONVERT", "NUMBERSTRING",
                 "FORECAST.ETS", "FORECAST.ETS.CONFINT",
                 "FORECAST.ETS.SEASONALITY",
                 "FORECAST.ETS.STAT"):
        result = defined_name_from_spec(
            {"name": name, "ref": "Data!$A$1"},
            [], ["Data"])
        assert "entry" not in result, name
        assert "formula word" in result["error"], name


def test_existing_defined_name_keeps_its_meaning():
    wb = _book("=Gauss(5)")
    wb["names"] = [{"name": "Gauss",
                    "ref": "LAMBDA(n,n+1000)"}]
    from backend.spreadsheet import evaluate_workbook
    assert evaluate_workbook(wb)[0]["K1"] == 1005


def test_known_functions_count_and_cell_info_stay():
    from backend.spreadsheet import KNOWN_FUNCTIONS
    assert len(KNOWN_FUNCTIONS) == 505  # +SINGLE P51B102-F  # P51B89-F CELL
    # CELL joined in P51B89-F (honest answers only;
    # filename "" = no file path, as Excel unsaved);
    # INFO stays #NAME? (no faked platform identity).
    assert _value('=CELL("filename")') == ""
    assert _value('=INFO("osversion")') == "#NAME?"


# ------------------------------------------------------------- JS mirror
def test_js_mirror_p51_family():
    script = """
import * as C from './mainfiles/frontend/js/features/create/spreadsheet_core.js';
const formulas = JSON.parse(process.argv[1]);
const out = [];
for (const formula of formulas) {
  const cells = {D1:{v:'North'},D2:{v:'Q1'},K1:{v:formula}};
  const seasonal = [20,30,25,35,22,32,27,37,24,34,29,39,26,36,31,41];
  const rising = [10,12,13,15,16,18,19,21,22,24,25,27];
  for (let i = 1; i <= 16; i += 1) {
    cells['A' + i] = {v:String(i)};
    cells['B' + i] = {v:String(seasonal[i - 1])};
    if (i <= 12) cells['C' + i] = {v:String(rising[i - 1])};
  }
  const wb = {sangam_sheet:1,
    sheets:[{name:'Data',cells}]};
  const values = C.evaluateWorkbook(
    C.normalizeWorkbook(wb))[0];
  out.push(values.K1 ?? null);
}
console.log(JSON.stringify(out));
"""
    formulas = [
        '=CONCATENATE("a",1,"b")',
        "=CONCATENATE(A1:A3)",
        "=PEARSON(C1:C12,A1:A12)",
        "=GAUSS(1)",
        "=PHI(0)",
        '=EUROCONVERT(100,"DEM","FRF")',
        '=EUROCONVERT(100,"DEM","FRF",FALSE,3)',
        "=NUMBERSTRING(123456789,1)",
        "=NUMBERSTRING(123,2)",
        "=FORECAST.ETS(17,B1:B16,A1:A16)",
        "=FORECAST.ETS(18,B1:B16,A1:A16)",
        "=FORECAST.ETS(13,C1:C12,A1:A12)",
        "=FORECAST.ETS.SEASONALITY(B1:B16,A1:A16)",
        "=FORECAST.ETS.SEASONALITY(C1:C12,A1:A12)",
        "=FORECAST.ETS.CONFINT(13,C1:C12,A1:A12)",
        "=FORECAST.ETS.STAT(C1:C12,A1:A12,1)",
        "=FORECAST.ETS.STAT(C1:C12,A1:A12,4)",
        "=FORECAST.ETS.STAT(C1:C12,A1:A12,5)",
        "=FORECAST.ETS.STAT(C1:C12,A1:A12,6)",
        "=FORECAST.ETS.STAT(C1:C12,A1:A12,7)",
        "=FORECAST.ETS(10,B1:B16,A1:A16)",
        "=FORECAST.ETS(17,B1:B15,A1:A16)",
    ]
    result = subprocess.run(
        ["node", "--input-type=module", "-e", script,
         json.dumps(formulas)],
        check=False, cwd=_ROOT, capture_output=True,
        text=True, timeout=60)
    assert result.returncode == 0, result.stderr
    got = json.loads(result.stdout)
    for formula, value in zip(formulas, got, strict=True):
        want = _value(formula)
        if isinstance(want, float):
            assert abs(value - want) < 1e-9, \
                (formula, value, want)
        else:
            assert value == want, (formula, value, want)
