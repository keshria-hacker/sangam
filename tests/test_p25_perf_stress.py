"""P25-PERF-STRESS: P24 sheet-rule quadratics, scrub quadratic,
unbounded user regex in eval/output validation.

Measured on base 728c9ff1 (CPU, shared machine):
- duplicate conditional rule: 50x50 cells 6.33 s (each cell rescanned
  the whole range); a 10,000-cell rule extrapolates to ~100 s.
- merge_at: 50,000 queries against 200 merges 25.7 s (re-parsing
  every merge range per query); a 250k-cell PDF export extrapolates
  past two minutes.
- _clean_print_areas: 20,000 distinct valid areas 2.66 s (list
  membership, no early exit though only 8 are kept).
- _list_options on an empty 5,000x200 source range: 0.60 s per check.
- workflow secret scrub: 10,000 template refs 2.13 s (one full-text
  replace per template to restore them).
- eval regex scorer / output-validation pattern: ``(a|aa)+$`` is
  exponential (26 chars ~0.1 s, doubling per ~2 chars) and unbounded.
"""
from __future__ import annotations

import random
import re
import time


def _sheet(**extra):
    sheet = {"name": "S", "cells": {}, "col_widths": {}, "rows": 50,
             "cols": 12, "freeze_rows": 0, "freeze_cols": 0,
             "charts": [], "filter": None, "print_areas": [],
             "print_area": None}
    sheet.update(extra)
    return sheet


def test_duplicate_conditional_is_not_quadratic():
    from backend.spreadsheet import conditional_styles, make_ref

    n = 50
    values = {make_ref(r, c): f"v{(r * n + c) % 97}"
              for r in range(1, n + 1) for c in range(1, n + 1)}
    sheet = _sheet(conditional=[{
        "range": f"A1:{make_ref(n, n)}", "kind": "duplicate",
        "values": [], "fill": "#ff0000"}])
    start = time.monotonic()
    styles = conditional_styles(sheet, values)
    assert time.monotonic() - start < 2
    assert len(styles) == n * n  # every value repeats


def test_duplicate_unique_conditional_matches_brute_force():
    from backend.spreadsheet import conditional_styles, make_ref

    rng = random.Random(25)
    pool = ["Apple", "apple", "BANANA", "banana", "", None, 3, 3.0,
            True, "TRUE", "x"]
    for kind in ("duplicate", "unique"):
        values = {}
        for r in range(1, 9):
            for c in range(1, 7):
                values[make_ref(r, c)] = rng.choice(pool)
        sheet = _sheet(conditional=[{
            "range": "A1:F8", "kind": kind, "values": [],
            "fill": "#00ff00"}])
        styles = conditional_styles(sheet, values)

        def text(v):
            if v is None:
                return ""
            if isinstance(v, bool):
                return "TRUE" if v else "FALSE"
            if isinstance(v, float) and v.is_integer():
                return str(int(v))
            return str(v)

        expected = set()
        for ref, value in values.items():
            if value is None or value == "":
                continue
            seen = sum(
                1 for other in values.values()
                if other not in (None, "")
                and text(other).casefold() == text(value).casefold())
            if (seen > 1) if kind == "duplicate" else (seen == 1):
                expected.add(ref)
        assert set(styles) == expected, kind


def test_merge_map_matches_merge_at_and_fill_is_fast():
    from backend.spreadsheet import fill_range, make_ref, merge_at, merge_map

    rng = random.Random(7)
    merges = ["A1:C2", "B2:D3", "E5:E9", "A10:Z10"]  # overlaps: first wins
    sheet = _sheet(merges=merges)
    grid = merge_map(sheet, 1, 1, 12, 30)
    for r in range(1, 13):
        for c in range(1, 31):
            assert grid.get((r, c)) == merge_at(sheet, r, c), (r, c)
    assert rng  # silence unused; deterministic cases above

    many = [f"A{1 + i * 25}:B{2 + i * 25}" for i in range(200)]
    wb = {"sangam_sheet": 1, "active": 0, "sheets": [_sheet(
        cells={"A1": {"v": "x"}}, merges=many, rows=5000, cols=200)]}
    start = time.monotonic()
    out = fill_range(wb, 0, "A1", f"A2:{make_ref(5000, 4)}")
    assert time.monotonic() - start < 3
    cells = out["sheets"][0]["cells"]
    assert cells["C3"]["v"] == "x"      # outside every merge: filled
    assert "B2" not in cells             # covered merge cell: untouched


def test_clean_print_areas_early_exit_exact():
    from backend.spreadsheet import _clean_print_areas, make_ref

    items = [f"{make_ref(r, c)}:{make_ref(r, c + 1)}"
             for r in range(1, 5001) for c in range(1, 50, 7)][:20000]
    start = time.monotonic()
    areas = _clean_print_areas(items)
    assert time.monotonic() - start < 1
    assert areas == items[:8]
    # Junk and duplicates before the kept eight behave as before.
    assert _clean_print_areas(
        ["junk", "b2:a1", "A1:B2", "C3:D4"]) == ["A1:B2", "C3:D4"]
    assert _clean_print_areas("A1:B2") == ["A1:B2"]


def test_list_options_reads_cells_not_empty_grid():
    from backend.spreadsheet import _list_options, col_to_letters

    rule = {"range": "A1:A5", "kind": "list", "source": "range",
            "values": [f"A1:{col_to_letters(200)}5000"]}
    start = time.monotonic()
    assert _list_options(_sheet(), rule) == []
    assert time.monotonic() - start < 0.3
    sheet = _sheet(cells={
        "B2": {"v": "second"}, "A1": {"v": "first"},
        "A3": {"v": "=1+1"}, "C1": {"v": ""}, "A2": {"v": "middle"}})
    rule["values"] = ["A1:C3"]
    # P28-OFFICE: a formula choice cell contributes its result,
    # as Excel's dropdown shows it.
    assert _list_options(sheet, rule) == [
        "first", "middle", "second", "2"]


def test_secret_scrub_template_restore_is_not_quadratic():
    from backend.workflows import _scrub_secret_text

    text = " ".join(f"{{{{input.x{i}}}}}" for i in range(10000))
    start = time.monotonic()
    cleaned, changed = _scrub_secret_text(text)
    assert time.monotonic() - start < 0.8
    assert cleaned == text and changed is False
    # Secrets still scrubbed, templates beside them still survive.
    cleaned, changed = _scrub_secret_text(
        "Authorization: Bearer abcdefgh12345678 for {{input.user}}")
    assert changed and "abcdefgh12345678" not in cleaned
    assert "{{input.user}}" in cleaned
    cleaned, changed = _scrub_secret_text("api_key=supersecretvalue {{x}}")
    assert changed and "supersecretvalue" not in cleaned
    assert "{{x}}" in cleaned


def test_eval_regex_scorer_is_bounded():
    from backend.eval_suites import _check

    scorer = {"type": "regex", "value": r"(a|aa)+$", "weight": 1.0}
    start = time.monotonic()
    result = _check(scorer, "a" * 40 + "b")
    assert time.monotonic() - start < 10
    assert result["passed"] is False
    assert "too long" in result["note"]
    ok = _check({"type": "regex", "value": r"\d{3}", "weight": 1.0},
                "code 123 ok")
    assert ok["passed"] is True


def test_output_validation_pattern_is_bounded():
    from backend.output_validation import validate_output, validate_schema

    start = time.monotonic()
    result = validate_output(
        "a" * 40 + "b", {"type": "string", "pattern": r"(a|aa)+$"})
    assert time.monotonic() - start < 10
    assert result["valid"] is False
    assert "too long" in result["errors"][0]["message"]
    # Ordinary patterns keep exact re.search semantics.
    for pattern, text in [(r"^\d+$", "123"), (r"^\d+$", "12a"),
                          (r"b.c", "abc"), (r"(?i)hello", "HELLO")]:
        got = validate_output(text, {"type": "string", "pattern": pattern})
        assert got["valid"] is (re.search(pattern, text) is not None)
    # An over-long pattern is a schema error, named plainly.
    check = validate_schema({"type": "string", "pattern": "a" * 1001})
    assert check["valid"] is False
    assert "1000" in check["errors"][0]["message"]
