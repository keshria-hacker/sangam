"""P51B95-F features/documents + docs/structure + tabs/journeys.

ODS quoted sheet names were broken both ways: importing a
LibreOffice ODS dropped the quotes ('My Sheet'!A1 became
My Sheet!A1, #NAME?; 'O''Brien' and '2024' likewise), and
Sangam's ODS export escaped an apostrophe as \\', which
LibreOffice reads #NAME?. LibreOffice-verified spellings:
[$'My Sheet'.A1], SUM([$'My Sheet'.A1:.B2]),
[$'O''Brien'.A1], [$'2024'.A1], SUM([$'My Sheet'.A:.A]).
Both directions now use '' doubling; older Sangam \\'
exports still import. Docs re-based to batches 1-94 /
682ce6525 / 963 MD. Tabs/journeys live results are in
P51B95-F.md.
"""
import json
import os
import re
import subprocess
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _wb():
    from backend.spreadsheet import normalize_workbook
    return normalize_workbook({"sangam_sheet": 1, "active": 0,
        "sheets": [
            {"name": "Sheet1", "cells": {
                "D1": {"v": "='My Sheet'!A1"},
                "D2": {"v": "=SUM('My Sheet'!A1:B2)"},
                "D3": {"v": "='O''Brien'!A1"},
                "D4": {"v": "='2024'!A1"},
                "D5": {"v": "=SUM('My Sheet'!A:A)"}}},
            {"name": "My Sheet",
             "cells": {"A1": {"v": 7}, "B2": {"v": 3}}},
            {"name": "O'Brien", "cells": {"A1": {"v": 11}}},
            {"name": "2024", "cells": {"A1": {"v": 13}}}]})


_EXPECTED = {"D1": 7, "D2": 10, "D3": 11, "D4": 13, "D5": 7}


def test_odf_quoted_sheet_import_spellings():
    from backend.document import odf_formula_to_excel
    # Exact LibreOffice ODS spellings (verified by conversion).
    assert odf_formula_to_excel(
        "of:=[$'My Sheet'.A1]") == "='My Sheet'!A1"
    assert odf_formula_to_excel(
        "of:=SUM([$'My Sheet'.A1:.B2])") == \
        "=SUM('My Sheet'!A1:B2)"
    assert odf_formula_to_excel(
        "of:=[$'O''Brien'.A1]") == "='O''Brien'!A1"
    assert odf_formula_to_excel(
        "of:=[$'2024'.A1]") == "='2024'!A1"
    assert odf_formula_to_excel(
        "of:=SUM([$'My Sheet'.A:.A])") == \
        "=SUM('My Sheet'!A:A)"
    # Sangam's older \' export spelling still imports.
    assert odf_formula_to_excel(
        r"of:=[$'O\'Brien'.A1]") == "='O''Brien'!A1"
    # Plain names stay plain; same-sheet refs unchanged.
    assert odf_formula_to_excel("of:=[Sheet2.A1]") == \
        "=Sheet2!A1"
    assert odf_formula_to_excel("of:=[$Sheet2.$A$1]") == \
        "=Sheet2!$A$1"
    assert odf_formula_to_excel("of:=SUM([.A1:.B2])") == \
        "=SUM(A1:B2)"


def test_excel_quoted_sheet_export_spellings():
    from backend.spreadsheet import excel_formula_to_odf
    assert excel_formula_to_odf("='My Sheet'!A1") == \
        "of:=[$'My Sheet'.A1]"
    # Was [$'O\'Brien'.A1] — #NAME? in LibreOffice.
    assert excel_formula_to_odf("='O''Brien'!A1") == \
        "of:=[$'O''Brien'.A1]"
    assert excel_formula_to_odf("='2024'!A1") == \
        "of:=[$'2024'.A1]"
    assert excel_formula_to_odf("=Sheet2!A1") == \
        "of:=[Sheet2.A1]"


def test_quoted_sheet_ods_xlsx_round_trip():
    from backend.spreadsheet import evaluate_workbook, export_ods, export_xlsx, import_sheet_file
    assert evaluate_workbook(_wb())[0] == _EXPECTED
    ods = import_sheet_file("s.ods", export_ods(_wb())[0])
    assert evaluate_workbook(ods)[0] == _EXPECTED
    assert ods["sheets"][0]["cells"]["D1"]["v"] == \
        "='My Sheet'!A1"
    xlsx = import_sheet_file("s.xlsx", export_xlsx(_wb()))
    assert evaluate_workbook(xlsx)[0] == _EXPECTED


def test_ods_address_quoted_sheet_round_trip():
    # Print ranges / charts / database ranges share this path.
    from backend.spreadsheet import _ods_range_address, _parse_ods_range
    addr = _ods_range_address("O'Brien", "A1", "C3")
    assert addr == "'O''Brien'.A1:'O''Brien'.C3"
    assert _parse_ods_range(addr) == ("O'Brien", "A1", "C3")
    # Older Sangam \' spelling still parses.
    assert _parse_ods_range(r"'O\'Brien'.A1:'O\'Brien'.C3") == \
        ("O'Brien", "A1", "C3")
    assert _parse_ods_range("'My Sheet'.A1:'My Sheet'.C3") == \
        ("My Sheet", "A1", "C3")


def test_js_grid_matches_quoted_sheets():
    script = """
import { evaluateWorkbook, parseWorkbook }
  from './mainfiles/frontend/js/features/create/spreadsheet_core.js';
const wb=parseWorkbook(JSON.stringify({sangam_sheet:1,sheets:[
{name:'Sheet1',cells:{D1:{v:"='My Sheet'!A1"},
D2:{v:"=SUM('My Sheet'!A1:B2)"},D3:{v:"='O''Brien'!A1"},
D4:{v:"='2024'!A1"}}},
{name:'My Sheet',cells:{A1:{v:'7'},B2:{v:'3'}}},
{name:"O'Brien",cells:{A1:{v:'11'}}},
{name:'2024',cells:{A1:{v:'13'}}}]}));
console.log(JSON.stringify(evaluateWorkbook(wb)[0]));
"""
    out = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        cwd=_ROOT, capture_output=True, text=True, timeout=30, check=False)
    assert out.returncode == 0, out.stderr
    vals = json.loads(out.stdout.strip().splitlines()[0])
    assert vals == {"D1": 7, "D2": 10, "D3": 11, "D4": 13}


def test_docs_current_to_batch94():
    # Suite Y1 re-pin: per-batch doc literals expired at the
    # development-one freeze (deleted batch records are history,
    # never re-added). Durable current-truth invariants only.
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    def read(rel):
        return (root / rel).read_text(encoding="utf-8")
    state = read("docs/planning/CURRENT_STATE.md")
    assert "development-one" in state
    assert "729 Implemented / 4 Partially / 0 Not implemented of 733" in state
    assert "454,508 / 455,000" in state
    assert "No push" in state and "no ZIP" in state
    index = read("docs/README.md")
    assert "729 Implemented / 4 Partially" in index
    assert "planning/CURRENT_STATE.md" in index
    assert "Where things live" in index
    links = read("docs/planning/ALL_GIVEN_LINKS.md")
    nums = [int(n) for n in re.findall(r"^\|\s*(\d+)\s*\|", links, re.M)]
    assert nums == list(range(1, 123))
    for rel in ("README.md", "ARCHITECTURE.md",
                "docs/planning/HANDOVER.md"):
        assert "Sangam" in read(rel), rel
