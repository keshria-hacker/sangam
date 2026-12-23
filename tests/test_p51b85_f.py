"""P51B85-F features/documents/Hindi + docs/structure + E2E.

Sheet defects found by customer-style probing at fcf347155:
^ was right-associative (2^3^2 = 512; Excel/Sheets = 64) and
comparisons coerced booleans (1=TRUE true, "a"<FALSE #VALUE!;
Excel type order number < text < FALSE < TRUE, equality only
within one type, a date is its serial). Both engines fixed.
Analyze/Hindi probed clean (Indian grouping, Devanagari digits).
Docs re-based to batches 1-84 / fcf347155 / 915 MD, old pins
kept as history. Tabs/journeys live results are recorded in
docs/planning/phase51/P51B85-F.md, not pinned here.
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


def test_power_is_left_associative_like_excel():
    assert _val("=2^3^2") == 64
    assert _val("=3^2^2") == 81
    assert _val("=2^-2^2") == 0.0625
    assert _val("=2^(3^2)") == 512  # explicit parens still tower
    assert _val("=-2^2") == 4       # unary binds tighter
    assert _val("=2^-2") == 0.25
    assert _val("=50%^2") == 0.25


def test_compare_uses_excel_type_order():
    assert _val("=1=TRUE") is False
    assert _val("=0=FALSE") is False
    assert _val('="TRUE"=TRUE') is False
    assert _val('="a"<FALSE') is True
    assert _val('=FALSE<"a"') is False
    assert _val('=TRUE>"a"') is True
    assert _val("=0<FALSE") is True
    assert _val("=FALSE<TRUE") is True
    assert _val('="a">999') is True
    assert _val("=DATE(2026,1,1)=46023") is True  # date = serial
    # Blank adopts the other type, as in Excel.
    assert _val("=A99=FALSE") is True
    assert _val("=A99=TRUE") is False
    assert _val('=A99=""') is True
    assert _val("=A99=0") is True
    # Same-type comparisons unchanged.
    assert _val('="a"="A"') is True
    assert _val("=2<10") is True
    assert _val('=IF(A1>5,"big","small")', {"A1": "10"}) == "big"


def test_js_grid_matches_power_and_compare():
    script = """
import { evaluateWorkbook, parseWorkbook } from './mainfiles/frontend/js/features/create/spreadsheet_core.js';
const cells={A1:{v:'=2^3^2'},A2:{v:'=1=TRUE'},A3:{v:'="a"<FALSE'},
A4:{v:'=DATE(2026,1,1)=46023'},A5:{v:'=A99=FALSE'},A6:{v:'=-2^2'}};
const wb=parseWorkbook(JSON.stringify(
  {sangam_sheet:1,sheets:[{name:'Sheet1',cells}]}));
console.log(JSON.stringify(evaluateWorkbook(wb)[0]));
"""
    out = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        cwd=_ROOT, capture_output=True, text=True, timeout=30, check=False)
    assert out.returncode == 0, out.stderr
    vals = json.loads(out.stdout.strip().splitlines()[-1])
    assert vals == {"A1": 64, "A2": False, "A3": True,
                    "A4": True, "A5": True, "A6": 4}


def test_empty_and_paren_cells_do_not_crash_sheet_or_analyze():
    # "" in "+-" is True: empty/"()" cells crashed the whole
    # workbook evaluation (sheet templates) and Analyze alike.
    assert _val("=SUM(A1:A3)", {"A1": "", "A2": "()", "A3": "5"}) == 5
    from backend.data_analysis import parse_csv
    ds = parse_csv("name,amount\nRam,()\nShyam,500")  # no crash
    assert ds.row_count == 2


def test_analyze_hindi_and_indian_amounts():
    from backend.data_analysis import compute_stats, parse_csv
    ds = parse_csv('name,amount\nRam,"1,23,456"\nShyam,"2,00,000"')
    assert compute_stats(ds)["columns"]["amount"]["sum"] == 323456.0
    ds = parse_csv("नाम,राशि\nराम,५००\nश्याम,१०००")
    assert compute_stats(ds)["columns"]["राशि"]["sum"] == 1500.0


def test_docs_current_to_batch84():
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
