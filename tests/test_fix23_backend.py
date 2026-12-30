"""FIX23 hunt — backend/content defects.

Probes: everyday text-tool fuzz over all 204 UI examples with
extreme-number mutations (0 crashes/non-finite — already hard),
known-formula spot checks (subnet/chmod/cron/barcode/SMS/roman —
all correct), document export in 8 formats over control chars /
unclosed fences / tables / CRLF / emoji (no crashes). 5 defect
groups fixed:

1. PDF page range "1-20000000" allocated 20M ints (4.3 s) before
   the bounds check ran; date add/add-working at year 1/9999
   edges raised OverflowError (500 shape), not a plain refusal.
2. CSV -> JSON with duplicate/blank headings silently dropped a
   column; JSON -> CSV wrote Python True/False; XML minify kept
   all inter-element whitespace and tidy/minify deleted comments;
   bill-split merged two distinct long names sharing a 60-char
   prefix into one person.
3. XLSX export wrote every negative amount as guarded text
   ("'-500", skipped by Excel sums), turned "007" into 7 and
   20-digit IDs into lossy numbers; text export truncated
   parenthesised URLs leaving a stray ")".
4. Data analysis: 1e308-scale stats overflowed stdev (500 shape),
   correlation could go NaN, verify_claim accepted tolerance=inf
   (every claim "matched") and NaN claimed/tolerance, and the
   expression evaluator stored bare 1e999 as inf and crashed on
   1e308**10 / (-1)**0.5 / 0**-1.

Synthetic data only; no network, no provider.
"""
from __future__ import annotations

import io
import os
import sys
import time
from pathlib import Path

import pytest

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


# ------------------------------------------------- 1. pages + dates

def test_parse_pages_huge_range_refused_before_allocating():
    from backend.everyday import EverydayError, parse_pages

    started = time.monotonic()
    with pytest.raises(EverydayError, match="page 6 is not in it"):
        parse_pages("1-20000000", 5)
    assert time.monotonic() - started < 1.0
    assert parse_pages("2-3,5", 5) == [1, 2, 4]
    assert parse_pages("", 3) == [0, 1, 2]
    with pytest.raises(EverydayError, match="page 0"):
        parse_pages("0-2", 5)


def test_date_tool_edges_plain_refusal_not_overflow():
    from backend.everyday import EverydayError, date_tool

    for args in [("add", "9999-12-31"), ("add", "0001-01-01"),
                 ("add_working", "9999-12-31"),
                 ("add_working", "0001-01-01")]:
        days = -5 if args[1].startswith("0001") else 5
        with pytest.raises(EverydayError, match="out of range"):
            date_tool(args[0], args[1], days=days)
    ok = date_tool("add", "2026-12-19", days=1)
    assert ok["result"] == "2026-12-20"


# ------------------------------------------- 2. format / split loss

def test_csv_to_json_duplicate_or_blank_heading_refused():
    from backend.everyday import format_data

    for text in ("a,a\n1,2", ",b\n1,2", "a,\n1,2"):
        out = format_data("csv", "to_json", text)
        assert out["ok"] is False, text
        assert "lose a column" in out["error"]
    ok = format_data("csv", "to_json", "a,b\n1,2")
    assert ok["ok"] and '"a": "1"' in ok["output"]
    # Validate/pretty keep both columns, so they stay allowed.
    assert format_data("csv", "validate", "a,a\n1,2")["ok"]


def test_json_to_csv_bool_null_keep_json_spelling():
    from backend.everyday import format_data

    out = format_data("json", "to_csv",
                      '[{"a": true, "b": false, "c": null, "d": 3}]')
    assert out["ok"]
    assert out["output"].splitlines()[1] == "true,false,null,3"


def test_xml_minify_actually_minifies_and_comments_survive():
    from backend.everyday import format_data

    out = format_data("xml", "minify",
                      "<a>\n  <b>  hi  </b>\n  <c/>\n</a>")
    assert out["ok"]
    assert out["output"] == "<a><b>  hi  </b><c /></a>"
    pretty = format_data("xml", "pretty",
                         "<a><!-- keep me --><b>1</b></a>")
    assert "<!-- keep me -->" in pretty["output"]
    mini = format_data("xml", "minify",
                       "<a>\n<!-- keep me -->\n<b>1</b></a>")
    assert "<!-- keep me -->" in mini["output"]


def test_split_distinct_long_names_not_merged():
    from backend.everyday import EverydayError, split_expenses

    long_a, long_b = "A" * 70 + "X", "A" * 70 + "Y"
    with pytest.raises(EverydayError, match="look the same"):
        split_expenses([long_a, long_b, "B"],
                       [{"payer": "B", "amount": 30}])
    # The FIX21 case still works: exact long payer matches.
    out = split_expenses([long_a, "B"],
                         [{"payer": long_a, "amount": 100}])
    assert out["total"] == 100.0
    # A different long payer sharing the prefix is refused plainly.
    with pytest.raises(EverydayError, match="exact name"):
        split_expenses([long_a, "B"],
                       [{"payer": long_b, "amount": 100}])


# ------------------------------------------------- 3. document export

def test_xlsx_negative_amounts_are_numbers_formulas_stay_text():
    from backend.document_export import _num, export_document
    from openpyxl import load_workbook

    assert _num("-500") == -500
    assert _num("-5.25") == -5.25
    assert _num("007") == "007"
    assert _num("12345678901234567890") == "12345678901234567890"
    assert _num("-2+2") == "'-2+2"
    assert _num("=SUM(A1)") == "'=SUM(A1)"
    assert _num("@SUM(A1)") == "'@SUM(A1)"
    result = export_document(
        "T", "name,amount\nAsha,-500\nRavi,300", "sheet", "xlsx")
    ws = load_workbook(io.BytesIO(result.data)).active
    cells = {(c.row, c.column): (c.value, c.data_type)
             for row in ws.iter_rows() for c in row}
    assert cells[(2, 2)] == (-500, "n")
    assert cells[(3, 2)] == (300, "n")


def test_text_export_parenthesised_url_no_stray_paren():
    from backend.document_export import export_document

    result = export_document(
        "T", "See [site](https://example.com/a_(b)) end",
        "document", "txt")
    # Round S-B: plain formats keep the address beside the
    # label (a text export used to lose every source silently);
    # the parenthesised URL still ends cleanly, no stray ")".
    assert result.data.decode() == \
        "See site (https://example.com/a_(b)) end"
    plain = export_document(
        "T", "See [site](https://example.com/x) end",
        "document", "txt")
    assert plain.data.decode() == "See site (https://example.com/x) end"


# ------------------------------------------------- 4. data analysis

def test_stats_huge_values_plain_refusal_not_overflow():
    from backend.data_analysis import DataAnalysisError, compute_stats, parse_csv

    ds = parse_csv("a,b\n1e308,1e308\n1e308,5\n-1e308,3")
    with pytest.raises(DataAnalysisError, match="too large"):
        compute_stats(ds)
    ok = compute_stats(parse_csv("a\n1\n2\n3"))
    assert ok["columns"]["a"]["mean"] == 2.0


def test_verify_claim_rejects_infinite_tolerance_and_nan():
    from backend.data_analysis import DataAnalysisError, parse_csv, verify_claim

    ds = parse_csv("a\n1\n2")
    for claim in (
            {"column": "a", "operation": "mean", "value": 999,
             "tolerance": float("inf")},
            {"column": "a", "operation": "mean",
             "value": float("nan")},
            {"column": "a", "operation": "mean", "value": 1.5,
             "tolerance": float("nan")},
            {"column": "a", "operation": "mean", "value": 1.5,
             "tolerance": True}):
        with pytest.raises(DataAnalysisError):
            verify_claim(ds, claim)
    good = verify_claim(ds, {"column": "a", "operation": "mean",
                             "value": 1.5})
    assert good["match"] is True


def test_expression_overflow_shapes_plain_refusal():
    from backend.data_analysis import DataAnalysisError, evaluate_expression

    for expr in ("1e999", "-1e999", "1e308 ** 10",
                 "(-1) ** 0.5", "0 ** -1"):
        with pytest.raises(DataAnalysisError):
            evaluate_expression(expr, {"a": 2.0}, {"a"})
    assert evaluate_expression("a * 3 + 1", {"a": 2.0}, {"a"}) == 7.0
