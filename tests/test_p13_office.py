"""P13-OFFICE: close the three recorded P12 sheet limits + find/replace.

Non-contiguous chart columns ("cols"), multi-column saved filter
(normalised to a list of conditions; the P12 single dict still reads),
multiple print areas ("print_areas", with "print_area" kept as the
derived first area for older readers), and sheet find & replace
(formulas are never rewritten). No AI; pie stays single-series and
pre-P13 charts/filters/print areas keep their meaning.
"""
from __future__ import annotations

import io
import json
import os
import subprocess
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _wb(cells, **sheet_kw):
    from backend.spreadsheet import normalize_workbook
    return normalize_workbook({"sangam_sheet": 1, "sheets": [
        {"name": "Sheet1", "cells": {k: (v if isinstance(v, dict)
                                         else {"v": v})
                                     for k, v in cells.items()},
         **sheet_kw}]})


# Month | Sales | Notes(text) | Expenses | Profit
_SHOP = {"A1": "Month", "B1": "Sales", "C1": "Notes", "D1": "Expenses",
         "E1": "Profit",
         "A2": "Jan", "B2": "10", "C2": "good", "D2": "4", "E2": "6",
         "A3": "Feb", "B3": "12", "C3": "slow", "D3": "5", "E3": "7",
         "A4": "Mar", "B4": "9", "C4": "good", "D4": "3", "E4": "6"}


# ------------------------------------------- non-contiguous chart columns
def test_chart_cols_pick_non_contiguous_series():
    from backend.spreadsheet import chart_data
    wb = _wb(_SHOP, charts=[{"id": "c", "kind": "bar", "title": "",
                             "range": "A1:E4", "cols": [2, 4]}])
    chart = wb["sheets"][0]["charts"][0]
    assert chart["cols"] == [2, 4] and chart["multi"] is True
    data = chart_data(wb, 0, chart)
    assert data["labels"] == ["Jan", "Feb", "Mar"]
    # Notes (C) and Profit (E) are not compared — only the picked columns.
    assert [s["name"] for s in data["series"]] == ["Sales", "Expenses"]
    assert data["series"][0]["values"] == [10, 12, 9]
    assert data["series"][1]["values"] == [4, 5, 3]


def test_chart_cols_single_pick_and_cleaning():
    from backend.spreadsheet import chart_data
    # One picked column is a plain single-series chart of that column,
    # even though it is not the last column of the range.
    wb = _wb(_SHOP, charts=[{"id": "c", "kind": "line", "title": "",
                             "range": "A1:E4", "cols": [2]}])
    chart = wb["sheets"][0]["charts"][0]
    data = chart_data(wb, 0, chart)
    assert [s["name"] for s in data["series"]] == ["Sales"]
    assert data["values"] == [10, 12, 9] and data["multi"] is False
    # Junk is dropped, duplicates collapse, order is kept; pie drops cols.
    wb = _wb(_SHOP, charts=[
        {"id": "a", "kind": "bar", "title": "", "range": "A1:E4",
         "cols": [4, 2, 4, 1, 99, "x", True]},
        {"id": "p", "kind": "pie", "title": "", "range": "A1:E4",
         "cols": [2, 4]}])
    a, p = wb["sheets"][0]["charts"]
    assert a["cols"] == [4, 2]
    assert [s["name"] for s in chart_data(wb, 0, a)["series"]] == \
        ["Expenses", "Sales"]
    assert "cols" not in p and "multi" not in p


def test_chart_cols_follow_structural_edits():
    from backend.spreadsheet import delete_col, insert_col
    wb = _wb(_SHOP, charts=[{"id": "c", "kind": "bar", "title": "",
                             "range": "A1:E4", "cols": [2, 4]}])
    # Insert before Sales: both picked columns move with their data.
    moved = insert_col(wb, 0, 2)["sheets"][0]["charts"][0]
    assert moved["cols"] == [3, 5]
    # Delete Expenses: that series goes, Sales stays.
    gone = delete_col(wb, 0, 4)["sheets"][0]["charts"][0]
    assert gone["cols"] == [2]
    # Deleting a range's first column shrinks it, rows intact
    # (pre-existing shrink bug: D1:E2 used to collapse to D2:D2).
    wb2 = _wb(_SHOP, charts=[{"id": "c", "kind": "bar", "title": "",
                              "range": "D1:E4"}],
              print_areas=["D1:E2"])
    shrunk = delete_col(wb2, 0, 4)["sheets"][0]
    assert shrunk["charts"][0]["range"] == "D1:D4"
    assert shrunk["print_areas"] == ["D1:D2"]


def test_chart_cols_xlsx_round_trip():
    from backend.spreadsheet import chart_data, export_xlsx, import_xlsx
    wb = _wb(_SHOP, charts=[{"id": "c", "kind": "bar", "title": "Shop",
                             "range": "A1:E4", "cols": [2, 4]}])
    data = export_xlsx(wb)
    from openpyxl import load_workbook
    ws = load_workbook(io.BytesIO(data)).active
    assert len(ws._charts) == 1 and len(ws._charts[0].series) == 2
    back = import_xlsx(data)
    charts = back["sheets"][0]["charts"]
    assert len(charts) == 1 and charts[0]["cols"] == [2, 4]
    assert charts[0]["range"] == "A1:D4"  # labels + picked columns only
    names = [s["name"] for s in chart_data(back, 0, charts[0])["series"]]
    assert names == ["Sales", "Expenses"]


def test_chart_cols_pdf_legend_only_picked():
    from backend.document_export import export_document
    from backend.spreadsheet import serialize_workbook
    wb = _wb(_SHOP, charts=[{"id": "c", "kind": "bar", "title": "Shop",
                             "range": "A1:E4", "cols": [2, 4]}])
    html = export_document("Shop", serialize_workbook(wb), "sheet", "html")
    assert b"Sales" in html.data and b"Expenses" in html.data


# ------------------------------------------------------- multi-column filter
def test_filter_list_model_and_legacy_dict():
    wb = _wb(_SHOP, filter=[{"col": 1, "text": "ja"},
                            {"col": 3, "text": " good "},
                            {"col": 1, "text": "feb"},   # last per column wins
                            {"col": "x", "text": "junk"}])
    assert wb["sheets"][0]["filter"] == [
        {"col": 3, "text": "good"}, {"col": 1, "text": "feb"}]
    # A P12 single-condition dict still reads, as a one-item list.
    wb = _wb(_SHOP, filter={"col": 3, "text": "good"})
    assert wb["sheets"][0]["filter"] == [{"col": 3, "text": "good"}]
    assert _wb(_SHOP, filter=[])["sheets"][0]["filter"] is None


def test_filter_conditions_must_all_match():
    from backend.spreadsheet import evaluate_workbook, row_hidden_by_filter
    wb = _wb(_SHOP, filter=[{"col": 1, "text": "a"},      # Jan, Mar
                            {"col": 3, "text": "good"}])  # Jan, Mar
    sheet = wb["sheets"][0]
    values = evaluate_workbook(wb)[0]
    assert [row_hidden_by_filter(sheet, values, r) for r in (2, 3, 4)] == \
        [False, True, False]
    wb = _wb(_SHOP, filter=[{"col": 1, "text": "jan"},
                            {"col": 3, "text": "slow"}])  # no row matches both
    sheet, values = wb["sheets"][0], evaluate_workbook(wb)[0]
    assert all(row_hidden_by_filter(sheet, values, r) for r in (2, 3, 4))


def test_filter_list_structure_and_xlsx():
    from backend.spreadsheet import delete_col, export_xlsx, import_xlsx
    wb = _wb(_SHOP, filter=[{"col": 1, "text": "jan"},
                            {"col": 3, "text": "good"}])
    # Deleting the Notes column drops only its condition.
    assert delete_col(wb, 0, 3)["sheets"][0]["filter"] == [
        {"col": 1, "text": "jan"}]
    data = export_xlsx(wb)
    from openpyxl import load_workbook
    ws = load_workbook(io.BytesIO(data)).active
    assert len(ws.auto_filter.filterColumn) == 2  # real Excel, both columns
    back = import_xlsx(data)["sheets"][0]
    assert back["filter"] == [{"col": 1, "text": "jan"},
                              {"col": 3, "text": "good"}]


def test_sheet_pdf_multi_filter_hides_rows():
    from backend.document_export import export_document
    from backend.spreadsheet import serialize_workbook
    wb = _wb(_SHOP, filter=[{"col": 1, "text": "a"},
                            {"col": 3, "text": "good"}])
    pdf = export_document("Shop", serialize_workbook(wb), "sheet", "pdf")
    assert b"Jan" in pdf.data and b"Mar" in pdf.data
    assert b"Feb" not in pdf.data
    assert "filter" in pdf.note.lower()


# -------------------------------------------------------- multiple print areas
def test_print_areas_model_and_legacy():
    wb = _wb(_SHOP, print_areas=["a1:b2", "D1:E2", "A1:B2", "junk"])
    sheet = wb["sheets"][0]
    assert sheet["print_areas"] == ["A1:B2", "D1:E2"]  # deduped, junk dropped
    assert sheet["print_area"] == "A1:B2"  # derived first, for old readers
    # A P12 single print_area still reads, as a one-item list.
    sheet = _wb(_SHOP, print_area="A1:C3")["sheets"][0]
    assert sheet["print_areas"] == ["A1:C3"]
    assert sheet["print_area"] == "A1:C3"
    sheet = _wb(_SHOP)["sheets"][0]
    assert sheet["print_areas"] == [] and sheet["print_area"] is None


def test_print_areas_structure_and_xlsx():
    from backend.spreadsheet import delete_col, export_xlsx, import_xlsx, insert_row
    wb = _wb(_SHOP, print_areas=["A1:B2", "D1:E2"])
    assert insert_row(wb, 0, 1)["sheets"][0]["print_areas"] == \
        ["A2:B3", "D2:E3"]
    # Deleting a column inside one area shrinks only that area.
    assert delete_col(wb, 0, 4)["sheets"][0]["print_areas"] == \
        ["A1:B2", "D1:D2"]
    data = export_xlsx(wb)
    back = import_xlsx(data)["sheets"][0]
    assert back["print_areas"] == ["A1:B2", "D1:E2"]
    assert back["print_area"] == "A1:B2"


def test_sheet_pdf_prints_every_area():
    from backend.document_export import export_document
    from backend.spreadsheet import serialize_workbook
    wb = _wb({**_SHOP, "A6": "Second", "B6": "block"},
             print_areas=["A1:B2", "A6:B6"])
    pdf = export_document("Shop", serialize_workbook(wb), "sheet", "pdf")
    assert b"Jan" in pdf.data and b"Second" in pdf.data
    assert b"Feb" not in pdf.data  # outside every print area
    assert "A1:B2" in pdf.note and "A6:B6" in pdf.note


# ------------------------------------------------------------- find & replace
def test_replace_in_sheet_text_only_never_formulas():
    from backend.spreadsheet import replace_in_sheet
    wb = _wb({"A1": "Apple pie", "A2": "apple", "A3": "=SUM(B1:B2)",
              "B1": "1", "B2": "2", "C1": "APPLES"})
    out, changed = replace_in_sheet(wb, 0, "apple", "mango")
    cells = out["sheets"][0]["cells"]
    assert changed == 3
    assert cells["A1"]["v"] == "mango pie"  # case-insensitive, literal
    assert cells["A2"]["v"] == "mango"
    assert cells["C1"]["v"] == "mangoS"
    assert cells["A3"]["v"] == "=SUM(B1:B2)"  # formulas untouched
    out2, changed2 = replace_in_sheet(wb, 0, "  ", "x")
    assert changed2 == 0
    assert out2["sheets"][0]["cells"]["A1"]["v"] == "Apple pie"
    # Replacing with nothing can empty a cell; it then disappears.
    out3, _ = replace_in_sheet(_wb({"A1": "gone"}), 0, "gone", "")
    assert "A1" not in out3["sheets"][0]["cells"]


# ------------------------------------------------------------------- frontend
def test_frontend_office_surface_p13():
    js = _ROOT / "mainfiles/frontend/js/features/create"
    grid = (js / "spreadsheet.js").read_text(encoding="utf-8")
    core = (js / "spreadsheet_core.js").read_text(encoding="utf-8")
    for needle in ("Only columns", "Add print area", "Replace all",
                   "formulas are not changed"):
        assert needle in grid, needle
    for needle in ("cols", "print_areas", "rowHiddenByFilter",
                   "replaceInSheet"):
        assert needle in core, needle
    tools = (_ROOT / "mainfiles/backend/tools/feature_tools.py").read_text(encoding="utf-8")
    assert "print_areas" in tools and "cols" in tools


def test_js_core_matches_python_p13():
    script = """
import { chartData, normalizeWorkbook, deleteCol, replaceInSheet,
  rowHiddenByFilter, evaluateWorkbook, serializeWorkbook }
  from './mainfiles/frontend/js/features/create/spreadsheet_core.js';
const wb = normalizeWorkbook({sangam_sheet: 1, sheets: [{name: 'S',
  cells: {A1:{v:'Month'},B1:{v:'Sales'},C1:{v:'Notes'},D1:{v:'Expenses'},
    A2:{v:'Jan'},B2:{v:'10'},C2:{v:'good'},D2:{v:'4'},
    A3:{v:'Feb'},B3:{v:'12'},C3:{v:'slow'},D3:{v:'5'}},
  filter: [{col: 1, text: 'a'}, {col: 3, text: 'good'}],
  print_areas: ['A1:B2', 'D1:D2'],
  charts: [{id:'c',kind:'bar',title:'',range:'A1:D3',cols:[2,4]}]}]});
const sheet = wb.sheets[0];
const data = chartData(wb, 0, sheet.charts[0]);
const values = evaluateWorkbook(wb)[0];
const after = deleteCol(JSON.parse(serializeWorkbook(wb)), 0, 3);
const [replaced, changed] = replaceInSheet(wb, 0, 'good', 'fine');
console.log(JSON.stringify({
  names: data.series.map((s) => s.name),
  filter: sheet.filter, areas: sheet.print_areas,
  firstArea: sheet.print_area,
  hidden: [2, 3].map((r) => rowHiddenByFilter(sheet, values, r)),
  filterAfterDelete: after.sheets[0].filter,
  colsAfterDelete: after.sheets[0].charts[0].cols,
  changed, cell: replaced.sheets[0].cells.C2.v}));
"""
    out = subprocess.run(["node", "--input-type=module", "-e", script],
                         check=False, cwd=_ROOT, capture_output=True,
                         text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    got = json.loads(out.stdout.strip().splitlines()[-1])
    assert got == {
        "names": ["Sales", "Expenses"],
        "filter": [{"col": 1, "text": "a"}, {"col": 3, "text": "good"}],
        "areas": ["A1:B2", "D1:D2"], "firstArea": "A1:B2",
        "hidden": [False, True],
        "filterAfterDelete": [{"col": 1, "text": "a"}],
        "colsAfterDelete": [2, 3],  # Notes deleted, Expenses shifts
        "changed": 1, "cell": "fine"}
