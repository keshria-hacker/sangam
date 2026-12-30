"""P51B88-F features/documents/Hindi + docs/structure + E2E.

Sheet defects found by customer-style probing at ea9e06d54,
continuing B87-F's honest remaining note: criteria and
lookup functions propagated an error cell anywhere in the
referenced range, and AND/OR/XOR #VALUE!d on a text or
="" cell reference. Verified against LibreOffice Calc
(Excel-compatible engine) before fixing: COUNTIF/SUMIF/
AVERAGEIF/COUNTIFS/SUMIFS/MAXIFS/MINIFS/AVERAGEIFS skip an
error cell in the criteria range (COUNTIF ">0" over
5/#DIV/0!/10 is 2, SUMIF totals 15 / 400 with a sum range),
an error cell matches only its own error-code criteria
("#DIV/0!" counts it), "<>" and "<>operand" (COUNTIF
"<>5" is 2), never a wildcard or ordering comparison; a
matched value-range error still propagates while an
unmatched one is ignored. Exact MATCH/VLOOKUP/HLOOKUP/
XLOOKUP/XMATCH skip error cells and find a later match
(MATCH(10,...) is 3), a miss is #N/A (XLOOKUP if_not_found
still answers), a matched return error propagates, and
INDEX reads a clean cell beside an error while the error
cell itself still errors. AND/OR/XOR ignore text/empty
cells arriving through a reference/range (AND(text-cell,
TRUE) and OR(=""-cell,TRUE) are TRUE; only-text is
#VALUE!), while direct text still #VALUE!s, an omitted
slot still reads FALSE and errors still propagate.
Docs re-based to batches 1-87 / ea9e06d54 / 930 MD, old
pins as history. Tabs/journeys live results are recorded
in docs/planning/phase51/P51B88-F.md, not pinned.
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

_CELLS = {"A1": "5", "A2": "=1/0", "A3": "10", "A4": "राम",
          "B1": "100", "B2": "=NA()", "B3": "300",
          "C1": '=""', "D1": "TRUE", "D2": "FALSE",
          "E1": "=1/0"}


def _val(formula, cells=None):
    from backend.spreadsheet import evaluate_workbook, normalize_workbook
    all_cells = dict(_CELLS if cells is None else cells)
    all_cells["Z1"] = formula
    wb = normalize_workbook({"sangam_sheet": 1, "active": 0, "sheets": [
        {"name": "Sheet1",
         "cells": {k: {"v": v} for k, v in all_cells.items()}}]})
    return evaluate_workbook(wb)[0]["Z1"]


def test_criteria_skip_error_cells_in_range():
    assert _val('=COUNTIF(A1:A3,">0")') == 2       # was #DIV/0!
    assert _val('=SUMIF(A1:A3,">0")') == 15
    assert _val('=SUMIF(A1:A3,">0",B1:B3)') == 400  # B2 #N/A unmatched
    assert _val('=AVERAGEIF(A1:A3,">0")') == 7.5
    assert _val('=COUNTIFS(A1:A3,">0",B1:B3,">0")') == 2
    assert _val('=SUMIFS(B1:B3,A1:A3,">0")') == 400
    assert _val('=MAXIFS(B1:B3,A1:A3,">0")') == 300
    assert _val('=MINIFS(B1:B3,A1:A3,">0")') == 100
    assert _val('=AVERAGEIFS(B1:B3,A1:A3,">0")') == 200
    assert _val('=COUNTIF(A1:A4,"र*")') == 1        # Hindi wildcard
    assert _val('=COUNTIF(B2:C2,"")') == 1          # blank beside #N/A


def test_criteria_error_cell_matching_rules():
    assert _val('=COUNTIF(A1:A3,"#DIV/0!")') == 1   # own code counts
    assert _val('=COUNTIF(A1:A3,"<>")') == 3        # non-empty
    assert _val('=COUNTIF(A1:A3,"<>5")') == 2       # error is not 5
    assert _val('=COUNTIF(A1:A3,"<>#DIV/0!")') == 2
    assert _val('=COUNTIF(A1:A3,"<>#N/A")') == 3
    assert _val('=COUNTIF(A1:A4,"*")') == 1         # text only
    assert _val('=COUNTIF(A1:A3,"")') == 0
    # A criteria cell that is itself an error still propagates.
    assert _val("=COUNTIF(A1:A3,E1)") == "#DIV/0!"
    # A matched value error propagates (SUMIF "<>5" matches it).
    assert _val('=SUMIF(A1:A3,"<>5",A1:A3)') == "#DIV/0!"
    assert _val('=SUMIF(A1:A3,"#DIV/0!")') == "#DIV/0!"


def test_exact_lookups_skip_error_cells():
    assert _val("=MATCH(10,A1:A3,0)") == 3          # was #DIV/0!
    assert _val("=MATCH(5,A1:A3,0)") == 1
    assert _val("=MATCH(99,A1:A3,0)") == "#N/A"
    assert _val("=VLOOKUP(10,A1:B3,2,FALSE)") == 300
    assert _val("=XLOOKUP(10,A1:A3,B1:B3)") == 300
    assert _val('=XLOOKUP(99,A1:A3,B1:B3,"none")') == "none"
    assert _val("=XMATCH(10,A1:A3)") == 3
    assert _val("=XMATCH(7,A1:A3,-1)") == 1
    assert _val("=INDEX(A1:B3,1,2)") == 100         # beside errors
    assert _val("=INDEX(A1:A3,2)") == "#DIV/0!"     # the error itself
    # Approximate scan ends at the error cell (LibreOffice).
    assert _val("=MATCH(10,A1:A3,1)") == 1


def test_logical_ignores_text_and_empty_references():
    assert _val("=AND(A4,TRUE)") is True            # was #VALUE!
    assert _val("=OR(C1,TRUE)") is True             # ="" cell
    assert _val("=AND(A4:A4,TRUE)") is True
    assert _val("=AND(D1:D2,A4)") is False
    assert _val("=OR(D2,A4)") is False
    assert _val("=XOR(A4,TRUE)") is True
    assert _val("=AND(A4)") == "#VALUE!"            # nothing logical
    assert _val("=OR(C1)") == "#VALUE!"
    assert _val('=AND("x",TRUE)') == "#VALUE!"      # direct text
    assert _val("=AND(TRUE,,TRUE)") is False        # omitted = FALSE
    assert _val("=AND(FALSE,1/0)") == "#DIV/0!"     # errors propagate
    assert _val("=AND(A1:A3)") == "#DIV/0!"


def test_js_grid_matches_criteria_lookup_logical_rules():
    script = """
import { evaluateWorkbook, parseWorkbook } from './mainfiles/frontend/js/features/create/spreadsheet_core.js';
const cells={A1:{v:'5'},A2:{v:'=1/0'},A3:{v:'10'},A4:{v:'राम'},
B1:{v:'100'},B2:{v:'=NA()'},B3:{v:'300'},C1:{v:'=""'},
D1:{v:'TRUE'},D2:{v:'FALSE'},
F1:{v:'=COUNTIF(A1:A3,">0")'},F2:{v:'=SUMIF(A1:A3,">0",B1:B3)'},
F3:{v:'=COUNTIF(A1:A3,"<>5")'},F4:{v:'=COUNTIF(A1:A3,"#DIV/0!")'},
F5:{v:'=MATCH(10,A1:A3,0)'},F6:{v:'=VLOOKUP(10,A1:B3,2,FALSE)'},
F7:{v:'=XLOOKUP(99,A1:A3,B1:B3,"none")'},F8:{v:'=XMATCH(10,A1:A3)'},
F9:{v:'=INDEX(A1:B3,1,2)'},G1:{v:'=AND(A4,TRUE)'},
G2:{v:'=OR(C1,TRUE)'},G3:{v:'=AND(A4)'},G4:{v:'=XOR(A4,TRUE)'},
G5:{v:'=MAXIFS(B1:B3,A1:A3,">0")'},G6:{v:'=SUMIF(A1:A3,"<>5",A1:A3)'},
G7:{v:'=AND(D1:D2,A4)'},G8:{v:'=COUNTIF(A1:A4,"र*")'}};
const wb=parseWorkbook(JSON.stringify(
  {sangam_sheet:1,sheets:[{name:'Sheet1',cells}]}));
console.log(JSON.stringify(evaluateWorkbook(wb)[0]));
"""
    out = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        cwd=_ROOT, capture_output=True, text=True, timeout=30, check=False)
    assert out.returncode == 0, out.stderr
    vals = json.loads(out.stdout.strip().splitlines()[-1])
    assert vals["F1"] == 2 and vals["F2"] == 400
    assert vals["F3"] == 2 and vals["F4"] == 1
    assert vals["F5"] == 3 and vals["F6"] == 300
    assert vals["F7"] == "none" and vals["F8"] == 3
    assert vals["F9"] == 100 and vals["G1"] is True
    assert vals["G2"] is True and vals["G3"] == "#VALUE!"
    assert vals["G4"] is True and vals["G5"] == 300
    assert vals["G6"] == "#DIV/0!" and vals["G7"] is False
    assert vals["G8"] == 1


def test_docs_current_to_batch87():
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
    assert nums == list(range(1, 126))  # given list grew to 125 entries
    for rel in ("README.md", "ARCHITECTURE.md",
                "docs/planning/HANDOVER.md"):
        assert "Sangam" in read(rel), rel
