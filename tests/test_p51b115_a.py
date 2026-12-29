"""P51B115-A spreadsheet CONVERT cell errors + instant
chat unit answers plain states (114-A remaining).

Probed first at base fd73398f0: sheet CONVERT was already
Excel-true in both engines (unknown/incompatible/empty/
non-text unit #N/A, wrong arity and non-number #VALUE!,
error cells propagate, overflow #VALUE!, no typed unit
ever echoed into a cell) — pinned here backend+JS so it
stays that way; changing the codes to sentences would
break ISNA/IFERROR and XLSX/ODS round-trip.

Instant chat had three real defects: "convert 5 ft 6 in
to cm" (and feet/in/into/word-number twins) was mangled
to the fake text "5 ft 6 to to cm" and refused as an
unknown unit; bare "5 ft 6 in in cm" / "height 5.6 feet
in cm" answered with the raw expression "(5)*30.48+...";
and tiny/huge true answers were shown wrong ("1 bit =
0 tb", 8e27 with invented digits). Valid conversions
are unchanged.
"""
import asyncio
import json
import math
import os
import subprocess
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

_FORMULAS = [
    '=CONVERT(1,"km","m")', '=CONVERT(68,"F","C")',
    '=CONVERT(1,"SECRETXYZ","m")', '=CONVERT(1,"m","SECRETXYZ")',
    '=CONVERT(1,"","m")', '=CONVERT(1," km","m")',
    '=CONVERT(1,"KM","M")', '=CONVERT("x","m","ft")',
    '=CONVERT(TRUE,"m","ft")', '=CONVERT(1,2,"ft")',
    '=CONVERT(1,"m")', '=CONVERT(1,"m","ft","x")',
    '=CONVERT(,"m","ft")', '=CONVERT(1,,"ft")',
    '=CONVERT(1e308,"km","mm")', '=CONVERT(-500,"C","F")',
    '=CONVERT(1,"m","kg")', '=CONVERT(A1,"m","ft")',
    '=CONVERT(1,A1,"ft")', '=CONVERT(NA(),"m","ft")',
    '=CONVERT(1,1/0,"ft")', '=CONVERT({1,2},"km","m")',
    '=CONVERT(1,{"km"},"m")',
    '=IFERROR(CONVERT(1,"SECRETXYZ","m"),"fallback")',
]
_EXPECTED = [
    1000.0, 20.0, "#N/A", "#N/A", "#N/A", "#N/A", "#N/A",
    "#VALUE!", 1 / 0.3048, "#N/A", "#VALUE!", "#VALUE!",
    0.0, "#N/A", "#VALUE!", -868.0, "#N/A", 0.0, "#N/A",
    "#N/A", "#DIV/0!", "#VALUE!", 1000.0, "fallback",
]


def _book():
    cells = {f"K{i}": {"v": formula}
             for i, formula in enumerate(_FORMULAS, 1)}
    return {"sangam_sheet": 1, "sheets": [
        {"name": "Data", "cells": cells}]}


def _check(values):
    for i, want in enumerate(_EXPECTED, 1):
        got = values[f"K{i}"]
        assert "SECRETXYZ" not in str(got), (i, got)
        if isinstance(want, float):
            assert math.isclose(got, want, rel_tol=1e-12), \
                (i, got, want)
        else:
            assert got == want, (i, got, want)


def test_sheet_convert_cell_errors_backend_js_parity():
    from backend.spreadsheet import evaluate_workbook
    _check(evaluate_workbook(_book())[0])
    script = """
import * as C from
  './mainfiles/frontend/js/features/create/spreadsheet_core.js';
const wb = JSON.parse(process.argv[1]);
console.log(JSON.stringify(
  C.evaluateWorkbook(C.normalizeWorkbook(wb))[0]));
"""
    result = subprocess.run(
        ["node", "--input-type=module", "-e", script,
         json.dumps(_book())],
        check=False, cwd=_ROOT, capture_output=True,
        text=True, timeout=60)
    assert result.returncode == 0, result.stderr
    _check(json.loads(result.stdout))


def _run(text):
    from backend.instant_commands import run_instant_command
    return asyncio.run(run_instant_command(
        None, user_id=1, text=text))


def test_instant_height_and_plain_unit_answers():
    from backend.instant_commands import parse_instant_command as parse
    # Height twins that were refused/mangled at base.
    for text in ("convert 5 ft 6 in to cm",
                 "convert 5 feet 6 in to cm",
                 "convert 5 ft 6 in in cm",
                 "convert 5 ft 6 in into cm",
                 "convert five ft six in to cm",
                 "convert five feet six inches to cm"):
        assert parse(text) == {
            "command": "convert", "explicit": True,
            "text": "5 ft 6 in to cm"}, text
        message = _run(text)["message"]
        assert message.startswith("5 ft 6 in = 167.64 cm."), \
            (text, message)
    # Bare height: plain answer, no raw expression.
    for text, start in (
            ("5 ft 6 in in cm", "5 ft 6 in = 167.64 cm."),
            ("height 5 feet 6 inches in cm",
             "5 ft 6 in = 167.64 cm."),
            ("height 5.6 feet in cm", "5.6 foot = 170.69 cm.")):
        message = _run(text)["message"]
        assert message.startswith(start), (text, message)
        assert "30.48" not in message, message
    # Height to a non-length / unknown unit: plain, no echo.
    for text in ("convert 5 ft 6 in to kg",
                 "convert 5 ft 6 in to SECRETXYZ"):
        message = _run(text)["message"]
        assert "Height is length" in message, message
        assert "SECRETXYZ" not in message, message
        assert "secretxyz" not in message, message
    # Unknown/mismatched units stay plain, never echo.
    for text in ("convert 5 SECRETXYZ to miles",
                 "convert 5 km to SECRETXYZ",
                 "convert 5 km to kg",
                 "convert -500 c to f"):
        message = _run(text)["message"]
        assert message.startswith("I cannot convert that: "), \
            message
        assert "SECRETXYZ" not in message, message
        assert "secretxyz" not in message, message
    # Valid answers unchanged.
    assert _run("convert 5 km to miles")["message"] == \
        "5 km = 3.107 mile. Converted with exact unit " \
        "definitions."
    assert _run("convert 100 c to f")["message"].startswith(
        "100 c = 212 f.")


def test_instant_tiny_and_huge_answers_shown_true():
    from backend.everyday import text_tool
    # Tiny true answers were shown as a plain 0 at base.
    out = text_tool("units", "1 bit to tb")
    assert out["value"] == 1.25e-13
    assert out["output"] == \
        "1 bit = 0.000000000000125 tb"
    assert _run("convert 0.0000001 mm to km")["message"] \
        .startswith("0.0000001 mm = 0.0000000000001 km.")
    # Huge answers printed invented float digits at base.
    out = text_tool(
        "units", "1000000000000000 tb to bit")
    assert out["output"] == (
        "1,000,000,000,000,000 tb = "
        "8,000,000,000,000,000,000,000,000,000 bit")
    # Ordinary shown numbers byte-identical to base.
    assert text_tool("units", "1 mm to km")["output"] == \
        "1 mm = 0.000001 km"
    assert text_tool("units", "1 inch to km")["output"] == \
        "1 inch = 0.0000254 km"
    assert text_tool(
        "units", "123456789 km to mile")["output"] == \
        "123,456,789 km = 76,712,492.17 mile"


def test_js_instant_candidate_parity():
    stubs = """
globalThis.localStorage = { getItem: () => null,
  setItem: () => {}, removeItem: () => {} };
globalThis.window = { addEventListener() {}, location: { hostname: 'localhost',
  port: '8001' } };
globalThis.document = { dispatchEvent: () => {},
  addEventListener: () => {},
  createElement: () => ({ set innerHTML(v) {
    this.value = v; }, value: '' }),
  getElementById: () => null, querySelector: () => null };
"""
    cases = ["convert 5 ft 6 in to cm",
             "convert five ft six in to cm",
             "5 ft 6 in in cm",
             "height 5 feet 6 inches in cm",
             "convert 1 bit to tb",
             "explain gravity sangam"]
    script = stubs + f"""
const m = await import(
  './mainfiles/frontend/js/features/chat/instant_commands.js');
console.log(JSON.stringify({json.dumps(cases)}
  .map((t) => m.isInstantCandidate(t))));
"""
    result = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        check=False, cwd=_ROOT, capture_output=True,
        text=True, timeout=30)
    assert result.returncode == 0, result.stderr
    assert json.loads(
        result.stdout.strip().splitlines()[-1]) == \
        [True, True, True, True, True, False]
