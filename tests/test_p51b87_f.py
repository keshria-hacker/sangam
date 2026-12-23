"""P51B87-F features/documents/Hindi + docs/structure + E2E.

Sheet defects found by customer-style probing at 281b83d12
(~240 formulas: criteria/lookup/text-Hindi/date/financial/
comparison all already right): the blank-vs-empty-string and
error-cell family was wrong on both engines. ISBLANK("")
and ISBLANK of a ="" cell were TRUE (Excel FALSE — only a
truly empty cell is blank); ISNUMBER/ISTEXT/ISLOGICAL/
ISBLANK propagated an error instead of answering FALSE
(ISNONTEXT of an error is TRUE); plain COUNT/COUNTA/
COUNTBLANK propagated error cells in a reference (COUNT
ignores them, COUNTA counts them, COUNTBLANK does neither —
SUBTOTAL already did this, verified P43); COUNTA of a range
holding a ="" formula cell did not count it (Excel counts
it, and COUNTBLANK counts it too). Direct error expressions
still propagate. Docs re-based to batches 1-86 / 281b83d12 /
925 MD, old pins as history. Tabs/journeys live results are
recorded in docs/planning/phase51/P51B87-F.md, not pinned.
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

_CELLS = {"A1": '=""', "A2": "राम", "B1": "5", "B2": "=1/0",
          "C1": "7", "C2": "=NA()"}


def _val(formula, cells=None):
    from backend.spreadsheet import evaluate_workbook, normalize_workbook
    all_cells = dict(_CELLS if cells is None else cells)
    all_cells["Z1"] = formula
    wb = normalize_workbook({"sangam_sheet": 1, "active": 0, "sheets": [
        {"name": "Sheet1",
         "cells": {k: {"v": v} for k, v in all_cells.items()}}]})
    return evaluate_workbook(wb)[0]["Z1"]


def test_isblank_only_truly_empty_cell():
    assert _val('=ISBLANK("")') is False      # was True
    assert _val("=ISBLANK(A1)") is False      # ="" cell, was True
    assert _val("=ISBLANK(A99)") is True      # truly blank
    assert _val("=ISBLANK(A2)") is False
    assert _val('=IF(ISBLANK(A1),"blank","not")') == "not"


def test_is_family_answers_about_errors():
    for formula in ("=ISNUMBER(1/0)", "=ISTEXT(1/0)",
                    "=ISBLANK(1/0)", "=ISLOGICAL(1/0)",
                    "=ISNUMBER(C2)", "=ISTEXT(B2)"):
        assert _val(formula) is False, formula  # was the error
    assert _val("=ISNONTEXT(1/0)") is True    # error is not text
    assert _val("=ISNONTEXT(B2)") is True
    assert _val('=ISNONTEXT("")') is False
    assert _val("=ISERROR(B2)") is True       # unchanged
    assert _val("=ISNA(C2)") is True


def test_count_counta_countblank_error_cells_in_reference():
    assert _val("=COUNT(B1:B2)") == 1         # ignores error
    assert _val("=COUNTA(B1:B2)") == 2        # counts error
    assert _val("=COUNTBLANK(B1:B2)") == 0    # error is not blank
    assert _val("=COUNT(B1:C2)") == 2         # 2-D range
    assert _val("=COUNTA(B1:C2)") == 4
    assert _val("=COUNT(B1:B2,1)") == 2       # multi-arg
    assert _val("=COUNTA(B1:B2,1)") == 3
    assert _val("=COUNT(B2)") == 0            # single ref
    assert _val("=COUNTA(B2)") == 1
    # A direct error expression still propagates.
    assert _val("=COUNT(1/0,5)") == "#DIV/0!"
    assert _val("=COUNTA(1/0,5)") == "#DIV/0!"
    # Other aggregates still propagate, as in Excel.
    assert _val("=SUM(B1:B2)") == "#DIV/0!"
    assert _val("=AVERAGE(B1:B2)") == "#DIV/0!"


def test_counta_counts_empty_string_formula_cell():
    assert _val("=COUNTA(A1:A2)") == 2        # was 1
    assert _val("=COUNTA(A1:A2,1)") == 3
    assert _val("=COUNTBLANK(A1:A2)") == 1    # Excel quirk: both
    assert _val("=SUBTOTAL(3,A1:A2)") == 2    # was 1
    assert _val("=SUBTOTAL(103,A1:A2)") == 2
    assert _val("=SUBTOTAL(2,B1:B2)") == 1    # P43 behaviour kept
    assert _val("=SUBTOTAL(3,B1:B2)") == 2
    assert _val('=COUNTA("")') == 1           # B86-F kept
    assert _val("=COUNTA(A99)") == 0


def test_js_grid_matches_blank_and_error_rules():
    script = """
import { evaluateWorkbook, parseWorkbook } from './mainfiles/frontend/js/features/create/spreadsheet_core.js';
const cells={A1:{v:'=""'},A2:{v:'राम'},B1:{v:'5'},B2:{v:'=1/0'},
C1:{v:'=ISBLANK("")'},C2:{v:'=ISBLANK(A1)'},C3:{v:'=ISBLANK(A99)'},
C4:{v:'=ISNUMBER(1/0)'},C5:{v:'=ISTEXT(B2)'},C6:{v:'=COUNT(B1:B2)'},
C7:{v:'=COUNTA(B1:B2)'},C8:{v:'=COUNTA(A1:A2)'},
C9:{v:'=COUNTBLANK(B1:B2)'},D1:{v:'=ISLOGICAL(1/0)'},
D2:{v:'=ISNONTEXT(B2)'},D3:{v:'=COUNT(B1:B2,1)'},
D4:{v:'=COUNTA(B1:B2,1)'},D5:{v:'=SUBTOTAL(3,A1:A2)'},
D6:{v:'=SUM(B1:B2)'}};
const wb=parseWorkbook(JSON.stringify(
  {sangam_sheet:1,sheets:[{name:'Sheet1',cells}]}));
console.log(JSON.stringify(evaluateWorkbook(wb)[0]));
"""
    out = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        cwd=_ROOT, capture_output=True, text=True, timeout=30, check=False)
    assert out.returncode == 0, out.stderr
    vals = json.loads(out.stdout.strip().splitlines()[-1])
    assert vals["C1"] is False and vals["C2"] is False
    assert vals["C3"] is True and vals["C4"] is False
    assert vals["C5"] is False and vals["C6"] == 1
    assert vals["C7"] == 2 and vals["C8"] == 2
    assert vals["C9"] == 0 and vals["D1"] is False
    assert vals["D2"] is True and vals["D3"] == 2
    assert vals["D4"] == 3 and vals["D5"] == 2
    assert vals["D6"] == "#DIV/0!"


def test_docs_current_to_batch86():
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
