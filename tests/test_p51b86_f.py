"""P51B86-F features/documents/Hindi + docs/structure + E2E.

Sheet defects found by customer-style probing at 37adf5bd9:
aggregates ignored values typed directly into the argument
list (SUM(TRUE,1) was 1, SUM("x",1) silently 1, COUNTA("")
was 0; Excel: 2, #VALUE!, 1) while the same values through
a cell/range are correctly ignored there. Both engines
fixed; reference/range reading (incl. Indian numeric text)
unchanged. (-2)^2% was #VALUE!, Excel #NUM!. Analyze
percent columns and duplicate-header rejection probed and
kept: both are recorded design, not defects. Docs re-based
to batches 1-85 / 37adf5bd9 / 920 MD, old pins as history.
Tabs/journeys live results are recorded in
docs/planning/phase51/P51B86-F.md, not pinned here.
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


def _val(formula, cells=None):
    from backend.spreadsheet import evaluate_workbook, normalize_workbook
    all_cells = dict(cells or {})
    all_cells["Z1"] = formula
    wb = normalize_workbook({"sangam_sheet": 1, "active": 0, "sheets": [
        {"name": "Sheet1",
         "cells": {k: {"v": v} for k, v in all_cells.items()}}]})
    return evaluate_workbook(wb)[0]["Z1"]


def test_direct_aggregate_arguments_coerce_like_excel():
    assert _val("=SUM(TRUE,1)") == 2
    assert _val("=SUM(FALSE,1)") == 1
    assert _val('=SUM("2",1)') == 3
    assert _val('=SUM("x",1)') == "#VALUE!"  # not silently 1
    assert _val('=SUM("")') == "#VALUE!"
    assert _val("=AVERAGE(TRUE,3)") == 2
    assert _val("=MAX(TRUE,0)") == 1
    assert _val("=MIN(FALSE,1)") == 0
    assert _val('=COUNT(TRUE,"2",1)') == 3
    assert _val('=COUNT("x",1)') == 1  # COUNT never errors on text
    assert _val("=SUM(DATE(2026,1,1))") == 46023  # direct date = serial
    assert _val("=MEDIAN(TRUE,3)") == 2
    assert _val("=LARGE(TRUE,1)") == 1
    assert _val('=PRODUCT("x",2)') == "#VALUE!"
    # Hindi/Indian direct amounts count, as in ranges.
    assert _val('=SUM("५००",1)') == 501
    assert _val('=SUM("₹500",1)') == 501


def test_reference_and_range_aggregates_unchanged():
    cells = {"A1": "TRUE", "A2": "5", "A3": "x"}
    assert _val("=SUM(A1)", cells) == 0       # bool cell ignored
    assert _val("=SUM(A1:A3)", cells) == 5
    assert _val("=COUNT(A1:A3)", cells) == 1
    assert _val("=AVERAGE(A1:A2)", cells) == 5
    assert _val("=SUM(1,,2)") == 3            # omitted still 0
    assert _val("=COUNT(1,,3)") == 3


def test_counta_written_empty_string_counts():
    assert _val('=COUNTA("")') == 1   # Excel; was 0
    assert _val("=COUNTA(A99)") == 0  # blank reference is not a value
    assert _val("=COUNTA(TRUE)") == 1


def test_negative_base_fractional_power_is_num():
    assert _val("=-2^2%") == "#NUM!"  # was #VALUE!
    assert _val("=(-8)^(1/3)") == "#NUM!"
    assert _val("=-2^2") == 4         # b85-F behaviour kept
    assert _val("=2^3^2") == 64


def test_js_grid_matches_direct_aggregate_rules():
    script = """
import { evaluateWorkbook, parseWorkbook } from './mainfiles/frontend/js/features/create/spreadsheet_core.js';
const cells={A1:{v:'TRUE'},A2:{v:'5'},
B1:{v:'=SUM(TRUE,1)'},B2:{v:'=SUM("x",1)'},B3:{v:'=COUNT("x",1)'},
B4:{v:'=COUNTA("")'},B5:{v:'=SUM(A1:A2)'},B6:{v:'=-2^2%'},
B7:{v:'=MEDIAN(TRUE,3)'},B8:{v:'=COUNTA(A99)'}};
const wb=parseWorkbook(JSON.stringify(
  {sangam_sheet:1,sheets:[{name:'Sheet1',cells}]}));
console.log(JSON.stringify(evaluateWorkbook(wb)[0]));
"""
    out = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        cwd=_ROOT, capture_output=True, text=True, timeout=30, check=False)
    assert out.returncode == 0, out.stderr
    vals = json.loads(out.stdout.strip().splitlines()[-1])
    assert vals["B1"] == 2 and vals["B2"] == "#VALUE!"
    assert vals["B3"] == 1 and vals["B4"] == 1
    assert vals["B5"] == 5 and vals["B6"] == "#NUM!"
    assert vals["B7"] == 2 and vals["B8"] == 0


def test_docs_current_to_batch85():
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
