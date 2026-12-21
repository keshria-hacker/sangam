"""P12-OFFICE: multi-series charts + saved filter + print area + outline.

Multi-series is opt-in per chart ("multi": true) so charts saved before
P12 keep their meaning (labels + last number column — the marks sheet
charts its Total column). Pie stays single-series honestly. No AI.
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


_SALES = {"A1": "Month", "B1": "Sales", "C1": "Expenses",
          "A2": "Jan", "B2": "10", "C2": "4",
          "A3": "Feb", "B3": "12",
          "A4": "Mar", "B4": "text", "C4": "7"}


# ------------------------------------------------------------- multi-series
def test_multi_series_chart_data_with_gaps():
    from backend.spreadsheet import chart_data
    wb = _wb(_SALES, charts=[{"id": "c", "kind": "bar", "title": "",
                              "range": "A1:C4", "multi": True}])
    chart = wb["sheets"][0]["charts"][0]
    assert chart["multi"] is True
    data = chart_data(wb, 0, chart)
    assert data["labels"] == ["Jan", "Feb", "Mar"]  # a row with any number stays
    assert [s["name"] for s in data["series"]] == ["Sales", "Expenses"]
    # Missing / text cells are gaps (None), never plotted as zero.
    assert data["series"][0]["values"] == [10, 12, None]
    assert data["series"][1]["values"] == [4, None, 7]
    assert data["values"] == [10, 12, None]  # first series, for old readers


def test_legacy_and_pie_charts_stay_single_series():
    from backend.spreadsheet import chart_data
    # No "multi" flag: pre-P12 meaning — labels + LAST number column.
    wb = _wb(_SALES, charts=[{"id": "c", "kind": "bar", "title": "",
                              "range": "A1:C4"}])
    data = chart_data(wb, 0, wb["sheets"][0]["charts"][0])
    assert data["labels"] == ["Jan", "Mar"] and data["values"] == [4, 7]
    assert len(data["series"]) == 1 and data["series"][0]["name"] == "Expenses"
    # Pie never becomes multi, even if asked.
    wb = _wb(_SALES, charts=[{"id": "c", "kind": "pie", "title": "",
                              "range": "A1:C4", "multi": True}])
    chart = wb["sheets"][0]["charts"][0]
    assert "multi" not in chart
    assert len(chart_data(wb, 0, chart)["series"]) == 1


def test_multi_series_without_heading_and_cap():
    from backend.spreadsheet import MAX_CHART_SERIES, chart_data
    wb = _wb({"A1": "Jan", "B1": "10", "C1": "4",
              "A2": "Feb", "B2": "12", "C2": "5"},
             charts=[{"id": "c", "kind": "line", "title": "",
                      "range": "A1:C2", "multi": True}])
    data = chart_data(wb, 0, wb["sheets"][0]["charts"][0])
    assert data["labels"] == ["Jan", "Feb"]  # first row is data, not heading
    assert [s["name"] for s in data["series"]] == ["Series 1", "Series 2"]
    cells = {"A1": "Item"}
    for i in range(2, 14):
        from backend.spreadsheet import make_ref
        cells[make_ref(1, i)] = f"S{i - 1}"
        cells[make_ref(2, i)] = str(i)
    cells["A2"] = "One"
    wb = _wb(cells, charts=[{"id": "c", "kind": "bar", "title": "T",
                             "range": "A1:M2", "multi": True}])
    data = chart_data(wb, 0, wb["sheets"][0]["charts"][0])
    assert len(data["series"]) == MAX_CHART_SERIES == 8


def test_multi_series_xlsx_round_trip():
    from backend.spreadsheet import export_xlsx, import_xlsx
    wb = _wb(_SALES, charts=[{"id": "c", "kind": "bar",
                              "title": "Sales and expenses",
                              "range": "A1:C4", "multi": True}])
    data = export_xlsx(wb)
    from openpyxl import load_workbook
    ws = load_workbook(io.BytesIO(data)).active
    assert len(ws._charts) == 1
    assert len(ws._charts[0].series) == 2          # real Excel multi-series
    assert ws._charts[0].legend is not None        # legend names the series
    back = import_xlsx(data)
    charts = back["sheets"][0]["charts"]
    assert len(charts) == 1 and charts[0]["kind"] == "bar"
    assert charts[0]["multi"] is True
    assert charts[0]["range"] == "A1:C4"           # heading row recovered
    assert charts[0]["title"] == "Sales and expenses"


def test_multi_series_pdf_and_html_legend():
    from backend.document_export import export_document
    from backend.spreadsheet import serialize_workbook
    wb = _wb(_SALES, charts=[{"id": "c", "kind": "line", "title": "Money",
                              "range": "A1:C4", "multi": True}])
    content = serialize_workbook(wb)
    pdf = export_document("Money", content, "sheet", "pdf")
    assert b"Sales" in pdf.data and b"Expenses" in pdf.data  # legend drawn
    html = export_document("Money", content, "sheet", "html")
    assert b"Sales" in html.data and b"Expenses" in html.data
    # One line per series, broken at gaps: Sales Jan-Feb, Expenses
    # Jan and Mar as separate points — never joined across a blank.
    assert html.data.count(b"<polyline") == 3


def test_marks_template_gains_subject_comparison():
    from backend.spreadsheet import chart_data, spreadsheet_template
    marks = spreadsheet_template("marks")
    charts = marks["sheets"][0]["charts"]
    assert len(charts) == 2
    multi = [c for c in charts if c.get("multi")]
    assert len(multi) == 1 and multi[0]["range"] == "A1:D11"
    marks["sheets"][0]["cells"].update(
        {"B2": {"v": "90"}, "C2": {"v": "80"}, "D2": {"v": "100"}})
    data = chart_data(marks, 0, multi[0])
    assert [s["name"] for s in data["series"]] == \
        ["Maths", "Science", "English"]


# ------------------------------------------------- saved filter/print area
def test_saved_filter_and_print_area_model_and_structure():
    from backend.spreadsheet import delete_col, insert_row
    wb = _wb(_SALES, filter={"col": 3, "text": " 4 "},
             print_area="b4:a1")
    sheet = wb["sheets"][0]
    # P13: filter normalises to a list of conditions (legacy dict reads).
    assert sheet["filter"] == [{"col": 3, "text": "4"}]
    assert sheet["print_area"] == "A1:B4"
    # Malformed extras are dropped, never sink the workbook.
    wb2 = _wb(_SALES, filter={"col": "x", "text": ""},
              print_area="not a range")
    assert wb2["sheets"][0]["filter"] is None
    assert wb2["sheets"][0]["print_area"] is None
    # Structural edits: filter column follows / clears; print area moves.
    assert delete_col(wb, 0, 2)["sheets"][0]["filter"][0]["col"] == 2
    assert delete_col(wb, 0, 3)["sheets"][0]["filter"] is None
    assert insert_row(wb, 0, 1)["sheets"][0]["print_area"] == "A2:B5"


def test_filter_and_print_area_xlsx_round_trip():
    from backend.spreadsheet import export_xlsx, import_xlsx
    wb = _wb(_SALES, filter={"col": 1, "text": "jan"},
             print_area="A1:C3")
    data = export_xlsx(wb)
    from openpyxl import load_workbook
    ws = load_workbook(io.BytesIO(data)).active
    assert ws.auto_filter.ref == "A1:C4"
    assert "A1:C3" in str(ws.print_area).replace("$", "")
    back = import_xlsx(data)["sheets"][0]
    assert back["filter"] == [{"col": 1, "text": "jan"}]
    assert back["print_area"] == "A1:C3"


def test_sheet_pdf_respects_print_area_and_filter():
    from backend.document_export import export_document
    from backend.spreadsheet import serialize_workbook
    wb = _wb({**_SALES, "A5": "Secret", "B5": "999", "C5": "1"},
             filter={"col": 1, "text": "jan"}, print_area="A1:C5")
    pdf = export_document("Money", serialize_workbook(wb), "sheet", "pdf")
    assert b"Jan" in pdf.data
    assert b"Feb" not in pdf.data and b"Secret" not in pdf.data
    assert "filter" in pdf.note.lower()  # honest note, data stays in sheet


# ------------------------------------------------------------- doc outline
def test_document_html_contents_anchors():
    from backend.document_export import export_document
    content = "# Report\n\nIntro.\n\n## Costs <b>\n\nText.\n\n## Next steps\n\nGo."
    html = export_document("Report", content, "doc", "html").data.decode()
    assert "Contents" in html
    assert 'href="#part-2"' in html and 'id="part-2"' in html
    assert "Costs &lt;b&gt;" in html  # heading text stays escaped


# ----------------------------------------------------------------- frontend
def test_frontend_office_surface_p12():
    js = _ROOT / "mainfiles/frontend/js/features/create"
    grid = (js / "spreadsheet.js").read_text(encoding="utf-8")
    core = (js / "spreadsheet_core.js").read_text(encoding="utf-8")
    hub = (js / "hub.js").read_text(encoding="utf-8")
    for needle in ("Compare all number columns", "Print only selection",
                   "Clear print area", "pie chart uses the last number column"):
        assert needle in grid, needle
    for needle in ("multi", "print_area", "filter"):
        assert needle in core, needle
    assert "Contents" in hub and "data-doc-outline" in hub
    # P51B88-B: surface styles split into surfaces.css (loaded
    # by index.html); pin against both sheets, not style.css only.
    css = ((_ROOT / "mainfiles/frontend/css/style.css").read_text(encoding="utf-8")
           + (_ROOT / "mainfiles/frontend/css/surfaces.css").read_text(encoding="utf-8"))
    assert ".create-doc-outline" in css


def test_js_core_matches_python_p12():
    script = """
import { chartData, chartSvg, normalizeWorkbook, deleteCol,
  serializeWorkbook } from './mainfiles/frontend/js/features/create/spreadsheet_core.js';
const wb = normalizeWorkbook({sangam_sheet: 1, sheets: [{name: 'S',
  cells: {A1:{v:'Month'},B1:{v:'Sales'},C1:{v:'Expenses'},
    A2:{v:'Jan'},B2:{v:'10'},C2:{v:'4'},A3:{v:'Feb'},B3:{v:'12'}},
  filter: {col: 3, text: '4'}, print_area: 'A1:C3',
  charts: [{id:'c',kind:'bar',title:'',range:'A1:C3',multi:true},
           {id:'p',kind:'pie',title:'',range:'A1:C3',multi:true}]}]});
const data = chartData(wb, 0, wb.sheets[0].charts[0]);
const svg = chartSvg(data);
const after = deleteCol(JSON.parse(serializeWorkbook(wb)), 0, 3);
console.log(JSON.stringify({
  names: data.series.map((s) => s.name),
  gaps: data.series[1].values,
  legend: svg.includes('Sales') && svg.includes('Expenses'),
  pieMulti: 'multi' in wb.sheets[0].charts[1],
  filter: wb.sheets[0].filter, printArea: wb.sheets[0].print_area,
  filterAfterDelete: after.sheets[0].filter}));
"""
    out = subprocess.run(["node", "--input-type=module", "-e", script],
                         check=False, cwd=_ROOT, capture_output=True,
                         text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    got = json.loads(out.stdout.strip().splitlines()[-1])
    assert got == {"names": ["Sales", "Expenses"], "gaps": [4, None],
                   "legend": True, "pieMulti": False,
                   "filter": [{"col": 3, "text": "4"}],
                   "printArea": "A1:C3", "filterAfterDelete": None}
