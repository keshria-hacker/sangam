"""P47-PERF: one parse per formula per evaluation.

Measured before (shared throttled VM, 5,999 distinct
formulas: a 5,000-cell chain plus 999 running-total
SUMs): evaluate_workbook median 0.191 s with the
global parse cache cleared, and the cache recorded
11,998 misses / 0 hits — every formula parsed twice
(spill scan, then evaluation) because the distinct
working set (5,999) exceeds the global LRU (4,096)
and cyclic access evicts each tree before its second
use. The evaluator now keeps its own parse cache,
bounded by the workbook being evaluated and freed
with it, so the spill scan's trees are the ones
evaluation reuses. No global cache growth (weak
laptop), no behaviour change: trees are never
mutated and parse errors are still not cached.
Measured after, same fixture and method: median
0.137-0.140 s (about 28% faster), 5,999 misses;
a small 100-cell workbook is unchanged at about
1.15 ms median. First-load is untouched (444,427 B
gz, budget 455,000 not raised).
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _big_workbook():
    cells = {"A1": {"v": "1"}}
    for i in range(2, 5001):
        cells[f"A{i}"] = {"v": f"=A{i - 1}+1"}
    for i in range(1, 1001):
        cells[f"B{i}"] = {"v": f"=SUM(A1:A{i})"}
    return {"sangam_sheet": 1, "sheets": [
        {"name": "Data", "cells": cells}]}


def test_each_formula_parsed_once_per_evaluation():
    from backend.spreadsheet import (
        _parse_formula,
        evaluate_workbook,
    )
    _parse_formula.cache_clear()
    values = evaluate_workbook(_big_workbook())[0]
    assert values["A5000"] == 5000
    assert values["B1000"] == 500500
    info = _parse_formula.cache_info()
    # 5,999 distinct formulas; before this batch the
    # same evaluation recorded 11,998 misses, 0 hits.
    assert info.misses <= 5999, info


def test_parse_cache_does_not_change_results():
    from backend.spreadsheet import evaluate_workbook
    wb = {"sangam_sheet": 1, "sheets": [
        {"name": "Data", "cells": {
            "A1": {"v": "2"}, "A2": {"v": "=A1*3"},
            "A3": {"v": "=SUM(A1:A2)"},
            "F1": {"v": "=SEQUENCE(2,2)"},
            "C1": {"v": "=1/0"},
            "D1": {"v": "=Nope(1)"}}}],
        "names": [{"name": "Double",
                   "ref": "LAMBDA(n,n*2)"}]}
    wb["sheets"][0]["cells"]["E1"] = {"v": "=Double(A3)"}
    values = evaluate_workbook(wb)[0]
    assert values["A2"] == 6
    assert values["A3"] == 8
    assert values["F1"] == 1 and values["G2"] == 4
    assert values["C1"] == "#DIV/0!"
    assert values["D1"] == "#NAME?"
    assert values["E1"] == 16
    # A second evaluation of the same workbook (the
    # export-after-edit path) answers identically.
    assert evaluate_workbook(wb)[0] == values
