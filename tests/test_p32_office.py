"""P32-OFFICE: defined names, LET, and visual spill.

Phase 31 left LET/LAMBDA and defined names unknown by name and
a bare array formula reading #VALUE! with no visual spill. An
ordinary workbook that names its tax rate or price range
imported with #NAME? cells and the names silently dropped.

Ground truth: LibreOffice 24.2.7.2 headless recalculation
(docs/planning/phase32/P32-OFFICE.md). LibreOffice calculates
defined names from both XLSX and ODS; it preserves _xlfn.LET
but cannot calculate LET yet, so LET follows Excel semantics
and the ODS export names the limit. LAMBDA stayed unknown by
name in P32 (P33-OFFICE evaluates it).
"""
from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


_NAMES_SENTINEL = object()


def _wb(formulas, cells=None, names=_NAMES_SENTINEL):
    merged = {
        "B1": {"v": "5"}, "B2": {"v": "7"},
        "B3": {"v": "100"}, "B4": {"v": "200"},
    }
    merged.update(cells or {})
    for i, formula in enumerate(formulas, 1):
        merged[f"Z{i}"] = {"v": formula}
    wb = {"sangam_sheet": 1, "active": 0, "sheets": [
        {"name": "Data", "cells": merged},
        {"name": "Other", "cells": {"A1": {"v": "42"}}}]}
    wb["names"] = _NAMES if names is _NAMES_SENTINEL else names
    return wb


_NAMES = [
    {"name": "TaxRate", "ref": "Data!$B$1"},
    {"name": "Prices", "ref": "Data!$B$1:$B$4"},
    {"name": "Double", "ref": "Data!$B$1*2"},
    {"name": "LocalRate", "ref": "$B$2", "sheet": "Data"},
    {"name": "Flat", "ref": "0.18"},
]


def _values(formulas, cells=None, names=_NAMES):
    from backend.spreadsheet import evaluate_workbook
    got = evaluate_workbook(_wb(formulas, cells, names))[0]
    return [got[f"Z{i}"] for i in range(1, len(formulas) + 1)]


def test_defined_names_evaluate_in_every_scope():
    formulas = [
        "=TaxRate*10", "=SUM(Prices)", "=Double+1", "=LocalRate",
        "=Data!LocalRate", "=Other!LocalRate", "=Flat*100",
        "=taxrate+1", "=NoSuchName", "=SUM(INDIRECT(\"Prices\"))",
        "=INDIRECT(\"TaxRate\")", "=INDIRECT(\"NoSuchName\")",
        "=ROW(Prices)", "=ROWS(Prices)", "=ISREF(TaxRate)",
        "=ISREF(Flat)", "=INDEX(Prices,3)",
        "=SUM(OFFSET(Prices,1,0,2))", "=AVERAGE(Prices)",
    ]
    assert _values(formulas) == [
        50, 312, 11, 7, 7, "#NAME?", 18.0, 6, "#NAME?", 312,
        # P43-OFFICE: ROW of a range is its row numbers
        # as an array (modern Excel), so in a column of
        # formulas it is a blocked spill, not the old
        # implicit-intersection 1.
        5, "#REF!", "#SPILL!", 4, True, False, 100, 107,
        78.0]
    # A workbook name reads from another sheet; a sheet-local
    # name does not leak there.
    from backend.spreadsheet import evaluate_workbook
    wb = _wb([], {"A1": {"v": "=TaxRate"}}, _NAMES)
    wb["sheets"][1]["cells"] = {
        "A1": {"v": "=TaxRate"}, "A2": {"v": "=LocalRate"},
        "A3": {"v": "=Data!LocalRate"}}
    other = evaluate_workbook(wb)[1]
    assert [other["A1"], other["A2"], other["A3"]] == [5, "#NAME?", 7]


def test_defined_name_edges_are_honest():
    from backend.spreadsheet import evaluate_workbook, normalize_workbook
    # Circular names, a broken name, a name-like spelling that
    # starts as a reference, and a unicode name.
    names = [
        {"name": "Alpha", "ref": "Beta+1"},
        {"name": "Beta", "ref": "Alpha+1"},
        {"name": "Broken", "ref": "Data!#REF!"},
        {"name": "Q1Sales", "ref": "Data!$B$3"},
        {"name": "कुल", "ref": "Data!$B$4"},
        {"name": "A1", "ref": "Data!$B$1"},
        {"name": "SUM", "ref": "Data!$B$1"},
        {"name": "_xlnm.Print_Area", "ref": "Data!$A$1"},
        {"name": "Ghost", "ref": "Data!$B$1", "sheet": "NoSheet"},
    ]
    wb = _wb(["=Alpha", "=Broken", "=Q1Sales+1", "=कुल+1"], names=names)
    kept = [n["name"] for n in normalize_workbook(wb)["names"]]
    assert kept == ["Alpha", "Beta", "Broken", "Q1Sales", "कुल"]
    got = evaluate_workbook(wb)[0]
    assert [got[f"Z{i}"] for i in range(1, 5)] == [
        "#CIRC!", "#REF!", 101, 201]
    # A name pointing at another file is never opened.
    wb = _wb(["=External"], names=[
        {"name": "External", "ref": "[Book.xlsx]Sheet1!$A$1"}])
    assert evaluate_workbook(wb)[0]["Z1"] == "#REF!"


def test_let_binds_names_like_excel():
    formulas = [
        "=LET(x,3,y,4,x*y)", "=LET(x,B3+B4,x/2)",
        "=LET(x,2,x*x)", "=LET(x,1,x,2,x)",
        "=LET(TaxRate,99,TaxRate)", "=LET(x,SORT(B1:B4),SUM(x))",
        "=LET(x,1,y,x+1,y*10)", "=LET(x,1)", "=LET(x,1,x,2)",
        "=LET(B1,1,B1)", "=LET(TRUE,1,TRUE)", "=LET(x,1,z)",
        "=SUM(LET(x,B1:B2,x))", "=_xlfn.LET(x,3,x+1)",
        "=LET(कुल,5,कुल*2)",
    ]
    assert _values(formulas) == [
        12, 150.0, 4, 2, 99, 312, 20, "#VALUE!", "#VALUE!",
        "#NAME?", "#NAME?", "#NAME?", 12, 4, 10]


def test_visual_spill_lands_blocks_and_reads_back():
    from backend.spreadsheet import evaluate_workbook, spill_overlay
    wb = {"sangam_sheet": 1, "sheets": [{"name": "S", "cells": {
        "B1": {"v": "3"}, "B2": {"v": "1"}, "B3": {"v": "2"},
        "A1": {"v": "=SORT(B1:B3)"}, "C1": {"v": "=A2+10"},
        "D1": {"v": "=SUM(A1:A3)"}, "E1": {"v": "=SEQUENCE(1,3)"},
        "A5": {"v": "=SORT(B1:B3)"}, "A6": {"v": "filled"},
        "H1": {"v": "=SUM(A5#)"},
    }}]}
    values = evaluate_workbook(wb)[0]
    assert values["A1"] == 1
    assert [values["A2"], values["A3"]] == [2, 3]
    assert values["C1"] == 12
    assert values["D1"] == 6
    assert [values["E1"], values["F1"], values["G1"]] == [1, 2, 3]
    # Blocked by the filled cell below: honest #SPILL! at the
    # anchor, and the spill reference has no spill range to
    # read, so it reads #REF! (P51B103-F, Excel's rule).
    assert values["A5"] == "#SPILL!"
    assert values["H1"] == "#REF!"
    assert spill_overlay(wb)[0] == {"A2": "A1", "A3": "A1",
                                     "F1": "E1", "G1": "E1"}
    # A filled cell inside the spill area blocks it, even when
    # that cell is itself a one-cell array formula.
    wb = {"sangam_sheet": 1, "sheets": [{"name": "S", "cells": {
        "A1": {"v": "=SEQUENCE(3)"}, "B2": {"v": "=SEQUENCE(1,1)"},
        "C1": {"v": "=SEQUENCE(3,2)"},
    }}]}
    values = evaluate_workbook(wb)[0]
    assert [values["A1"], values["A2"], values["A3"]] == [1, 2, 3]
    assert values["C1"] == 1
    assert values["D3"] == 6


def test_spill_overlap_and_bounds():
    from backend.spreadsheet import evaluate_workbook
    wb = {"sangam_sheet": 1, "sheets": [{"name": "S", "cells": {
        "A1": {"v": "=SEQUENCE(2,2)"},
        "C2": {"v": "=SEQUENCE(2,2)"},
        "B3": {"v": "=SEQUENCE(2,2)"},
    }}]}
    values = evaluate_workbook(wb)[0]
    # A1 lands A1:B2, C2 lands C2:D3, B3 would cover C3 which
    # C2 already spilled into, so B3 is blocked.
    assert values["A1"] == 1 and values["B2"] == 4
    assert values["C2"] == 1 and values["D3"] == 4
    assert values["B3"] == "#SPILL!"
    # A spill past the sheet edge is #SPILL!, not a crash.
    wb = {"sangam_sheet": 1, "sheets": [{"name": "S", "cells": {
        "A5000": {"v": "=SEQUENCE(2)"}}}]}
    assert evaluate_workbook(wb)[0]["A5000"] == "#SPILL!"


def test_xlsx_names_and_let_round_trip():
    from backend.spreadsheet import evaluate_workbook, export_notes, export_xlsx, import_xlsx
    wb = _wb(["=TaxRate*10", "=SUM(Prices)", "=LocalRate",
              "=LET(x,3,x+1)", "=LAMBDA(x,x*2)(21)"])
    data = export_xlsx(wb)
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        book_xml = archive.read("xl/workbook.xml").decode()
        sheet_xml = archive.read("xl/worksheets/sheet1.xml").decode()
    assert 'name="TaxRate"' in book_xml
    assert 'name="LocalRate" localSheetId="0"' in book_xml
    assert "_xlfn.LET" in sheet_xml
    assert "_xlfn.LAMBDA" in sheet_xml
    back = import_xlsx(data)
    assert {n["name"] for n in back["names"]} == {
        "TaxRate", "Prices", "Double", "LocalRate", "Flat"}
    values = evaluate_workbook(back)[0]
    # LAMBDA evaluates since P33-OFFICE (was #NAME? in P32).
    assert [values[f"Z{i}"] for i in range(1, 6)] == [
        50, 312, 7, 4, 42]
    assert export_notes(wb, "xlsx") == []


def test_ods_names_and_let_round_trip_and_note():
    from backend.spreadsheet import evaluate_workbook, export_notes, export_ods, import_ods
    wb = _wb(["=TaxRate*10", "=SUM(Prices)", "=LocalRate",
              "=LET(x,3,x+1)", "=Double"])
    data, _note = export_ods(wb)
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        content = archive.read("content.xml").decode()
    assert "table:named-range" in content
    assert 'table:name="TaxRate"' in content
    assert "table:named-expression" in content  # Double / Flat
    assert "_xlfn.LET" in content
    back = import_ods(data)
    assert {n["name"] for n in back["names"]} == {
        "TaxRate", "Prices", "Double", "LocalRate", "Flat"}
    local = [n for n in back["names"] if n["name"] == "LocalRate"]
    assert local[0].get("sheet") == "Data"
    values = evaluate_workbook(back)[0]
    assert [values[f"Z{i}"] for i in range(1, 6)] == [
        50, 312, 7, 4, 10]
    notes = export_notes(wb, "ods")
    assert any("LET" in note for note in notes), notes


def test_rules_may_use_let_and_defined_names():
    from backend.spreadsheet import conditional_rule_from_spec
    ok = conditional_rule_from_spec({
        "range": "B1:B4", "kind": "formula",
        "value": "=LET(x,B1*2,x>50)", "fill": "#ffc7ce"}, _NAMES)
    assert "error" not in ok, ok
    ok = conditional_rule_from_spec({
        "range": "B1:B4", "kind": "formula",
        "value": "=B1>TaxRate", "fill": "#ffc7ce"}, _NAMES)
    assert "error" not in ok, ok
    bad = conditional_rule_from_spec({
        "range": "B1:B4", "kind": "formula",
        "value": "=B1>NoSuchName", "fill": "#ffc7ce"}, _NAMES)
    assert "NoSuchName" in bad.get("error", ""), bad


def test_structural_edits_follow_names_not_other_sheets():
    from backend.spreadsheet import fill_range, insert_row
    wb = {"sangam_sheet": 1, "names": [
        {"name": "TaxRate", "ref": "Data!$B$2"},
        {"name": "LocalRate", "ref": "$B$2", "sheet": "Data"}],
        "sheets": [
            {"name": "Data", "cells": {
                "A1": {"v": "=Other!A5"}, "A2": {"v": "=Q1Sales+B1"}}},
            {"name": "Other", "cells": {
                "A5": {"v": "9"}, "B1": {"v": "=Data!A5"}}}]}
    out = insert_row(wb, 0, 1)
    # Other!A5 keeps pointing at Other's A5 (it used to shift).
    assert out["sheets"][0]["cells"]["A2"]["v"] == "=Other!A5"
    assert out["sheets"][1]["cells"]["B1"]["v"] == "=Data!A6"
    refs = {n["name"]: n["ref"] for n in out["names"]}
    assert refs == {"TaxRate": "Data!$B$3", "LocalRate": "$B$3"}
    # Fill does not mangle a name that starts like a reference.
    filled = fill_range(wb, 0, "A2", "A3:A3")
    assert filled["sheets"][0]["cells"]["A3"]["v"] == "=Q1Sales+B2"


def test_unseen_states_stay_honest():
    from backend.spreadsheet import (
        SpreadsheetError,
        evaluate_workbook,
        export_csv,
        import_csv,
        import_ods,
        import_xlsx,
    )
    with pytest.raises(SpreadsheetError):
        import_xlsx(b"not a zip")
    with pytest.raises(SpreadsheetError):
        import_ods(b"PK\x03\x04junk")
    # Unicode sheet name, unquoted reference.
    wb = {"sangam_sheet": 1, "sheets": [
        {"name": "डेटा", "cells": {"A1": {"v": "7"}}},
        {"name": "S", "cells": {"A1": {"v": "=डेटा!A1"}}}]}
    assert evaluate_workbook(wb)[1]["A1"] == 7
    # Spilled values past the last filled cell reach CSV.
    wb = {"sangam_sheet": 1, "sheets": [{"name": "S", "cells": {
        "A1": {"v": "=SEQUENCE(3)"}}}]}
    assert export_csv(wb) == b"1\r\n2\r\n3\r\n"
    # A flood of defined names is bounded, not a hang.
    names = [{"name": f"Name{i}", "ref": "Data!$B$1"}
             for i in range(5000)]
    from backend.spreadsheet import normalize_workbook
    assert len(normalize_workbook(
        _wb([], names=names))["names"]) == 500
    # CSV unicode still reads.
    book = import_csv("नाम,राशि\nक,5".encode())
    assert evaluate_workbook(book)[0]["B2"] == 5


def test_js_mirror_agrees_on_names_let_and_spill():
    formulas = [
        "=TaxRate*10", "=SUM(Prices)", "=LocalRate",
        "=Data!LocalRate", "=Other!LocalRate", "=NoSuchName",
        "=LET(x,3,y,4,x*y)", "=LET(x,SORT(B1:B4),SUM(x))",
        "=LET(x,1)", "=SUM(INDIRECT(\"Prices\"))",
        "=ROW(Prices)", "=ISREF(TaxRate)",
    ]
    cells = {"AA1": {"v": "=SORT(B1:B4)"}, "AB1": {"v": "=AA2+1"}}
    wb = _wb(formulas, cells)
    script = """
import { evaluateWorkbook, spillOverlay }
  from './mainfiles/frontend/js/features/create/spreadsheet_core.js';
const wb = JSON.parse(process.argv[1]);
const values = evaluateWorkbook(wb)[0];
console.log(JSON.stringify({ values,
  overlay: spillOverlay(wb)[0] }));
"""
    out = subprocess.run(
        ["node", "--input-type=module", "-e", script,
         json.dumps(wb)],
        cwd=_ROOT, check=False, capture_output=True, text=True,
        timeout=60)
    assert out.returncode == 0, out.stderr
    got = json.loads(out.stdout)
    expected = _values(formulas, cells)
    for i, want in enumerate(expected, 1):
        assert got["values"][f"Z{i}"] == want, (
            formulas[i - 1], got["values"][f"Z{i}"], want)
    assert got["values"]["AA1"] == 5
    assert got["values"]["AA2"] == 7
    assert got["values"]["AB1"] == 8
    assert got["overlay"] == {"AA2": "AA1", "AA3": "AA1",
                              "AA4": "AA1"}
