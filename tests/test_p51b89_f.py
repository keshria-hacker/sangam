"""P51B89-F features/documents/Hindi + docs/structure + E2E.

CELL joined both sheet engines (it was #NAME? since P48,
recorded again as B88-F's honest remaining): only answers
Sangam truly knows, verified against LibreOffice Calc
before implementing — address/row/col of the reference
(range reads its top-left, no reference reads the current
cell), contents (blank 0, error propagates, Hindi text as
is) and type v/l/b (error and boolean v, text and ="" l,
blank b), column width in Excel units (the px/7 the XLSX
export writes), format code of Sangam's own fmt (G/F2/P2/
C2), text label prefix "'", and honest ""/0 for filename
(no file path; Excel's unsaved answer), protect, color and
parentheses (no such features to report). A plain value is
#REF!, an unknown info type #VALUE!. INFO stays #NAME?
(no faked platform identity). KNOWN_FUNCTIONS 502 -> 503.
Docs re-based to batches 1-88 / ebcfc118a / 935 MD, old
pins as history. Tabs/journeys live results are recorded
in docs/planning/phase51/P51B89-F.md, not pinned.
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

_CELLS = {"A1": {"v": "5", "fmt": "percent"},
          "B1": {"v": "राम"}, "C1": {"v": "TRUE"},
          "D1": {"v": "=1/0"}, "E1": {"v": '=""'},
          "G1": {"v": "2.5", "fmt": "currency"}}


def _val(formula, cells=None):
    from backend.spreadsheet import evaluate_workbook, normalize_workbook
    all_cells = dict(_CELLS if cells is None else cells)
    all_cells["Z9"] = {"v": formula}
    wb = normalize_workbook({"sangam_sheet": 1, "active": 0, "sheets": [
        {"name": "Sheet1", "cells": all_cells,
         "col_widths": {"A": 140}}]})
    return evaluate_workbook(wb)[0]["Z9"]


def test_cell_reference_answers():
    assert _val('=CELL("row",B1)') == 1          # was #NAME?
    assert _val('=CELL("col",B1)') == 2
    assert _val('=CELL("address",B1)') == "$B$1"
    assert _val('=CELL("address",A1:B2)') == "$A$1"  # top-left
    assert _val('=CELL("row",A5:B9)') == 5
    assert _val('=CELL("ROW",b1)') == 1          # case-free
    assert _val('=CELL("row")') == 9             # current cell
    assert _val('=CELL("address")') == "$Z$9"
    assert _val('=CELL("contents",5)') == "#REF!"    # not a cell
    assert _val('=CELL("bogus",A1)') == "#VALUE!"


def test_cell_contents_and_type():
    assert _val('=CELL("contents",A1)') == 5
    assert _val('=CELL("contents",B1)') == "राम"  # Hindi label
    assert _val('=CELL("contents",C1)') is True
    assert _val('=CELL("contents",F1)') == 0      # blank
    assert _val('=CELL("contents",D1)') == "#DIV/0!"  # propagates
    assert _val('=CELL("type",A1)') == "v"
    assert _val('=CELL("type",B1)') == "l"
    assert _val('=CELL("type",C1)') == "v"        # boolean
    assert _val('=CELL("type",D1)') == "v"        # error
    assert _val('=CELL("type",E1)') == "l"        # =""
    assert _val('=CELL("type",F1)') == "b"        # blank


def test_cell_honest_metadata():
    assert _val('=CELL("width",A1)') == 20        # 140px / 7
    assert _val('=CELL("width",B1)') == 17        # default 120px
    assert _val('=CELL("format",A1)') == "P2"
    assert _val('=CELL("format",G1)') == "C2"
    assert _val('=CELL("format",B1)') == "G"
    assert _val('=CELL("prefix",B1)') == "'"
    assert _val('=CELL("prefix",A1)') == ""
    assert _val('=CELL("filename",A1)') == ""     # no file path
    assert _val('=CELL("protect",A1)') == 0
    assert _val('=CELL("color",A1)') == 0
    assert _val('=CELL("parentheses",A1)') == 0
    assert _val('=INFO("osversion")') == "#NAME?"  # stays honest
    from backend.spreadsheet import KNOWN_FUNCTIONS
    assert len(KNOWN_FUNCTIONS) == 505 and "CELL" in KNOWN_FUNCTIONS  # +DBCS P51B91-F, +SINGLE P51B102-F


def test_js_grid_matches_cell_rules():
    script = """
import { evaluateWorkbook, parseWorkbook } from './mainfiles/frontend/js/features/create/spreadsheet_core.js';
const cells={A1:{v:'5',fmt:'percent'},B1:{v:'राम'},C1:{v:'TRUE'},
D1:{v:'=1/0'},E1:{v:'=""'},
F1:{v:'=CELL("row",B1)'},F2:{v:'=CELL("address",B1)'},
F3:{v:'=CELL("contents",B1)'},F4:{v:'=CELL("type",D1)'},
F5:{v:'=CELL("type",E1)'},F6:{v:'=CELL("type",H1)'},
F7:{v:'=CELL("contents",H1)'},F8:{v:'=CELL("contents",D1)'},
G1:{v:'=CELL("width",A1)'},G2:{v:'=CELL("format",A1)'},
G3:{v:'=CELL("prefix",B1)'},G4:{v:'=CELL("filename",A1)'},
G5:{v:'=CELL("contents",5)'},G6:{v:'=CELL("bogus",A1)'},
G7:{v:'=CELL("address")'},G8:{v:'=INFO("osversion")'}};
const wb=parseWorkbook(JSON.stringify(
  {sangam_sheet:1,sheets:[{name:'Sheet1',cells,
   col_widths:{A:140}}]}));
console.log(JSON.stringify(evaluateWorkbook(wb)[0]));
"""
    out = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        cwd=_ROOT, capture_output=True, text=True, timeout=30, check=False)
    assert out.returncode == 0, out.stderr
    vals = json.loads(out.stdout.strip().splitlines()[-1])
    assert vals["F1"] == 1 and vals["F2"] == "$B$1"
    assert vals["F3"] == "राम" and vals["F4"] == "v"
    assert vals["F5"] == "l" and vals["F6"] == "b"
    assert vals["F7"] == 0 and vals["F8"] == "#DIV/0!"
    assert vals["G1"] == 20 and vals["G2"] == "P2"
    assert vals["G3"] == "'" and vals["G4"] == ""
    assert vals["G5"] == "#REF!" and vals["G6"] == "#VALUE!"
    assert vals["G7"] == "$G$7" and vals["G8"] == "#NAME?"


def test_docs_current_to_batch88():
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
