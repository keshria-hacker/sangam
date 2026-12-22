"""P48-OFFICE: the reference-inspection family.

HYPERLINK and AREAS (pre-2007, bare in XLSX and ODS —
verified calculating in LibreOffice 24.2.7.2 both
formats) plus ISFORMULA, FORMULATEXT, SHEET and
SHEETS (Excel 2013, _xlfn. in XLSX — bare reads
#NAME? in LibreOffice, verified; bare in ODS, except
FORMULATEXT whose native ODS spelling is FORMULA,
verified by LibreOffice conversion both ways).
Six functions in both engines (KNOWN_FUNCTIONS
471 -> 477).

CELL/INFO stay #NAME? deliberately: their format
codes and platform answers (INFO "system"/"release",
CELL "filename"/"format") would need Sangam to fake
an Excel/Windows identity or invent codes — a product
decision, recorded in the phase doc, not a slice.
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


def _book(formulas, extra=None, names=None):
    cells = {
        "A1": {"v": "5"}, "A2": {"v": "hello"},
        "A3": {"v": "=A1*2"}, "A4": {"v": "=A1+1"},
        "B1": {"v": "https://example.com"},
    }
    if extra:
        cells.update(extra)
    for i, formula in enumerate(formulas, 1):
        cells[f"K{i}"] = {"v": formula}
    wb = {"sangam_sheet": 1, "sheets": [
        {"name": "Data", "cells": cells},
        {"name": "Second", "cells": {
            "A1": {"v": "99"}, "A2": {"v": "=A1+1"}}}]}
    if names:
        wb["names"] = names
    return wb


def _values(formulas, **kwargs):
    from backend.spreadsheet import evaluate_workbook
    values = evaluate_workbook(_book(formulas, **kwargs))[0]
    return [values.get(f"K{i}")
            for i in range(1, len(formulas) + 1)]


def _value(formula, **kwargs):
    return _values([formula], **kwargs)[0]


# ------------------------------------------------------------- HYPERLINK
def test_hyperlink_shows_friendly_text():
    # Verified against LibreOffice 24.2.7.2.
    assert _value(
        '=HYPERLINK("https://example.com","Example")') \
        == "Example"
    assert _value('=HYPERLINK("https://example.com")') \
        == "https://example.com"
    assert _value('=HYPERLINK("#Data!A1","go")') == "go"
    assert _value('=HYPERLINK("mailto:a@b.com","mail")') \
        == "mail"
    assert _value('=HYPERLINK("","x")') == "x"
    assert _value('=HYPERLINK(123,"x")') == "x"
    assert _value(
        '=HYPERLINK("https://example.com",123)') == "123"
    assert _value('=HYPERLINK(B1,"site")') == "site"
    assert _value('=HYPERLINK("https://e.com",A3)') == "10"
    assert _value('=HYPERLINK("https://e.com","")') == ""
    for formula in ("=HYPERLINK()",
                    '=HYPERLINK("a","b","c")'):
        assert _value(formula) == "#VALUE!", formula


# ------------------------------------------------- ISFORMULA/FORMULATEXT
def test_isformula_reads_the_cell_not_its_value():
    assert _value("=ISFORMULA(A3)") is True
    assert _value("=ISFORMULA(A1)") is False
    assert _value("=ISFORMULA(A2)") is False
    assert _value("=ISFORMULA(Z9)") is False
    # A range is not one formula cell (verified).
    assert _value("=ISFORMULA(A3:A4)") is False
    assert _value("=ISFORMULA(A1:A4)") is False
    # A plain value is simply not a formula (verified).
    assert _value("=ISFORMULA(5)") is False
    assert _value('=ISFORMULA("x")') is False
    assert _value("=ISFORMULA(Second!A2)") is True
    assert _value('=ISFORMULA(INDIRECT("A3"))') is True
    assert _value("=ISFORMULA(OFFSET(A3,0,0))") is True
    assert _value("=ISFORMULA(INDEX(A1:A4,3))") is True
    for formula in ("=ISFORMULA()", "=ISFORMULA(A1,A1)"):
        assert _value(formula) == "#VALUE!", formula


def test_formulatext_returns_the_stored_formula():
    assert _value("=FORMULATEXT(A3)") == "=A1*2"
    assert _value("=FORMULATEXT(Second!A2)") == "=A1+1"
    assert _value('=FORMULATEXT(INDIRECT("A3"))') == "=A1*2"
    assert _value("=FORMULATEXT(OFFSET(A1,2,0))") == "=A1*2"
    # No formula there is #N/A, never made-up text
    # (verified).
    for formula in ("=FORMULATEXT(A1)", "=FORMULATEXT(A2)",
                    "=FORMULATEXT(Z9)", "=FORMULATEXT(5)"):
        assert _value(formula) == "#N/A", formula
    # A range is #VALUE! (verified).
    assert _value("=FORMULATEXT(A1:A3)") == "#VALUE!"
    for formula in ("=FORMULATEXT()",
                    "=FORMULATEXT(A1,A1)"):
        assert _value(formula) == "#VALUE!", formula


def test_defined_name_reference_inspection():
    names = [{"name": "Prices", "ref": "Data!$A$3"}]
    assert _value("=ISFORMULA(Prices)", names=names) is True
    assert _value("=FORMULATEXT(Prices)",
                  names=names) == "=A1*2"
    assert _value("=SHEET(Prices)", names=names) == 1
    assert _value("=AREAS(Prices)", names=names) == 1


# ---------------------------------------------------------- SHEET/SHEETS
def test_sheet_and_sheets_count_position():
    assert _value("=SHEET()") == 1
    assert _value("=SHEET(A1)") == 1
    assert _value("=SHEET(Second!A1)") == 2
    assert _value("=SHEET(Second!A1:B2)") == 2
    assert _value('=SHEET(INDIRECT("Second!A1"))') == 2
    # A sheet name as text reads that sheet (verified).
    assert _value('=SHEET("Second")') == 2
    assert _value('=SHEET("second")') == 2
    # An unknown sheet name is #N/A (LibreOffice
    # Err:502, verified; Excel's #N/A kept).
    assert _value('=SHEET("Nope")') == "#N/A"
    assert _value("=SHEET(5)") == "#VALUE!"
    assert _value("=SHEET(A1,A1)") == "#VALUE!"
    assert _value("=SHEETS()") == 2
    # A reference spans one sheet here: 3-D references
    # do not parse yet (verified single-sheet = 1).
    assert _value("=SHEETS(Second!A1)") == 1
    assert _value("=SHEETS(A1:B2)") == 1
    assert _value('=SHEETS(INDIRECT("A1"))') == 1
    assert _value('=SHEETS("Second")') == "#VALUE!"
    assert _value("=SHEETS(A1,A1)") == "#VALUE!"


def test_sheet_no_argument_on_second_sheet():
    from backend.spreadsheet import evaluate_workbook
    wb = _book([])
    wb["sheets"][1]["cells"]["K1"] = {"v": "=SHEET()"}
    wb["sheets"][1]["cells"]["K2"] = {"v": "=SHEETS()"}
    values = evaluate_workbook(wb)[1]
    assert values["K1"] == 2
    assert values["K2"] == 2


# ----------------------------------------------------------------- AREAS
def test_areas_counts_one_reference():
    assert _value("=AREAS(A1)") == 1
    assert _value("=AREAS(A1:B2)") == 1
    assert _value('=AREAS(INDIRECT("A1:B2"))') == 1
    assert _value("=AREAS(OFFSET(A1,0,0,2,2))") == 1
    assert _value("=AREAS(Second!A1:B2)") == 1
    # Not a reference is #VALUE! (verified Err:504).
    for formula in ("=AREAS(5)", "=AREAS()",
                    "=AREAS(A1,A1)"):
        assert _value(formula) == "#VALUE!", formula


# --------------------------------------------------------- file spelling
def _file_wb():
    return _book([
        '=HYPERLINK("https://example.com","Example")',
        "=ISFORMULA(A3)",
        "=FORMULATEXT(A3)",
        "=SHEET(Second!A1)",
        "=SHEETS()",
        "=AREAS(A1:B2)"])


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
    # HYPERLINK/AREAS ride bare (LibreOffice calculates
    # them, verified); the Excel 2013 four ride _xlfn.
    # (bare reads #NAME? in LibreOffice, verified;
    # _xlfn. calculates there).
    assert "HYPERLINK(" in text
    assert "_xlfn.HYPERLINK" not in text
    assert "AREAS(" in text
    assert "_xlfn.AREAS" not in text
    for name in ("ISFORMULA", "FORMULATEXT", "SHEET",
                 "SHEETS"):
        assert f"_xlfn.{name}(" in text, name
    values = evaluate_workbook(import_xlsx(data))[0]
    assert values["K1"] == "Example"
    assert values["K2"] is True
    assert values["K3"] == "=A1*2"
    assert values["K4"] == 2
    assert values["K5"] == 2
    assert values["K6"] == 1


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
    # Bare in ODS for five of them (LibreOffice
    # calculates them natively, verified);
    # FORMULATEXT rides its native ODS spelling
    # FORMULA (verified by LibreOffice conversion:
    # _xlfn.FORMULATEXT in XLSX becomes FORMULA in
    # ODS and back). No export note: all six
    # calculate in LibreOffice.
    assert "HYPERLINK(" in content
    assert "ISFORMULA(" in content
    assert "FORMULA(" in content
    assert "FORMULATEXT(" not in content
    assert "SHEET(" in content
    assert "AREAS(" in content
    notes = export_notes(wb, "ods")
    for name in ("HYPERLINK", "ISFORMULA", "FORMULATEXT",
                 "SHEET", "AREAS"):
        assert not any(name in note for note in notes), name
    values = evaluate_workbook(import_ods(data))[0]
    assert values["K1"] == "Example"
    assert values["K2"] is True
    assert values["K3"] == "=A1*2"
    assert values["K4"] == 2
    assert values["K5"] == 2
    assert values["K6"] == 1


def test_defined_name_cannot_shadow_new_functions():
    from backend.spreadsheet import defined_name_from_spec
    for name in ("HYPERLINK", "ISFORMULA", "FORMULATEXT",
                 "SHEET", "SHEETS", "AREAS"):
        result = defined_name_from_spec(
            {"name": name, "ref": "Data!$A$1"},
            [], ["Data"])
        assert "entry" not in result, name
        assert "formula word" in result["error"], name


def test_existing_defined_name_keeps_its_meaning():
    wb = _book(["=Sheet(5)", "=Hyperlink(5)"],
               names=[
                   {"name": "Sheet",
                    "ref": "LAMBDA(n,n+1000)"},
                   {"name": "Hyperlink",
                    "ref": "LAMBDA(n,n+2000)"}])
    from backend.spreadsheet import evaluate_workbook
    values = evaluate_workbook(wb)[0]
    assert values["K1"] == 1005
    assert values["K2"] == 2005


def test_known_functions_count():
    from backend.spreadsheet import KNOWN_FUNCTIONS
    assert len(KNOWN_FUNCTIONS) == 505  # +SINGLE P51B102-F  # P51B89-F CELL: 502 -> 503


# ------------------------------------------------------------- JS mirror
def test_js_mirror_p48_family():
    script = """
import * as C from './mainfiles/frontend/js/features/create/spreadsheet_core.js';
const wb = JSON.parse(process.argv[1]);
const book = C.normalizeWorkbook(wb);
console.log(JSON.stringify(C.evaluateWorkbook(book)[0]));
"""
    formulas = [
        '=HYPERLINK("https://example.com","Example")',
        '=HYPERLINK("https://example.com")',
        '=HYPERLINK(123,"x")',
        "=ISFORMULA(A3)",
        "=ISFORMULA(A1)",
        "=ISFORMULA(A3:A4)",
        "=ISFORMULA(5)",
        "=FORMULATEXT(A3)",
        "=FORMULATEXT(A1)",
        "=FORMULATEXT(A1:A3)",
        "=SHEET()",
        "=SHEET(Second!A1)",
        '=SHEET("Second")',
        '=SHEET("Nope")',
        "=SHEETS()",
        "=SHEETS(Second!A1)",
        "=AREAS(A1:B2)",
        "=AREAS(5)",
        '=FORMULATEXT(INDIRECT("A3"))',
        "=ISFORMULA(INDEX(A1:A4,3))"]
    wb = _book(formulas)
    result = subprocess.run(
        ["node", "--input-type=module", "-e", script,
         json.dumps(wb)],
        check=False, cwd=_ROOT, capture_output=True,
        text=True, timeout=60)
    assert result.returncode == 0, result.stderr
    values = json.loads(result.stdout)
    expected = [
        "Example", "https://example.com", "x",
        True, False, False, False,
        "=A1*2", "#N/A", "#VALUE!",
        1, 2, 2, "#N/A", 2, 1, 1, "#VALUE!",
        "=A1*2", True]
    for i, want in enumerate(expected, 1):
        got = values[f"K{i}"]
        assert got == want, (i, got, want)
