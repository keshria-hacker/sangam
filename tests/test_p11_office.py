"""P11-OFFICE: spreadsheet/slides/documents depth, no AI needed.

Charts (bar/line/pie from a range, in-app model + Excel/PDF/HTML),
freeze panes, sort with formula-following, filter/print UI, sheet
templates (budget/marks/inventory), slide layouts + artwork + PDF
handout, document templates + table insert + print page setup.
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


# ------------------------------------------------------------------ charts
def test_chart_model_validation_and_data():
    import pytest
    from backend.spreadsheet import SpreadsheetError, chart_data, normalize_workbook
    wb = _wb({"A1": "Item", "B1": "Amount", "A2": "Rent", "B2": "10000",
              "A3": "Food", "B3": "=3000+3000", "A4": "Notes", "B4": "text"},
             charts=[{"id": "c1", "kind": "pie", "title": "",
                      "range": "b4:a1"}])
    chart = wb["sheets"][0]["charts"][0]
    assert chart["range"] == "A1:B4"  # normalised
    data = chart_data(wb, 0, chart)
    assert data["labels"] == ["Rent", "Food"]  # text value dropped
    assert data["values"] == [10000, 6000]     # formula read live
    assert data["title"] == "Amount"           # heading names it
    with pytest.raises(SpreadsheetError):
        normalize_workbook({"sangam_sheet": 1, "sheets": [
            {"name": "S", "cells": {},
             "charts": [{"kind": "radar", "range": "A1:B2"}]}]})
    with pytest.raises(SpreadsheetError):
        normalize_workbook({"sangam_sheet": 1, "sheets": [
            {"name": "S", "cells": {},
             "charts": [{"kind": "bar", "range": "A1:B99999"}]}]})


def test_chart_range_follows_structural_edits():
    from backend.spreadsheet import delete_row, insert_row
    wb = _wb({"A1": "Item", "B1": "Amt", "A2": "Rent", "B2": "5"},
             freeze_rows=1,
             charts=[{"id": "c", "kind": "bar", "title": "T",
                      "range": "A1:B2"}])
    wb2 = insert_row(wb, 0, 2)
    assert wb2["sheets"][0]["charts"][0]["range"] == "A1:B3"
    assert wb2["sheets"][0]["freeze_rows"] == 1
    wb3 = delete_row(wb, 0, 1)
    assert wb3["sheets"][0]["freeze_rows"] == 0
    wb4 = delete_row(delete_row(wb, 0, 2), 0, 1)
    assert wb4["sheets"][0]["charts"] == []  # whole range deleted


def test_xlsx_chart_and_freeze_round_trip():
    from backend.spreadsheet import export_xlsx, import_xlsx, spreadsheet_template
    wb = spreadsheet_template("budget")
    wb["sheets"][0]["cells"].update({"B2": {"v": "10000"},
                                    "B3": {"v": "6000"}})
    data = export_xlsx(wb)
    from openpyxl import load_workbook
    ws = load_workbook(io.BytesIO(data)).active
    assert ws.freeze_panes == "A2"
    assert len(ws._charts) == 1
    assert type(ws._charts[0]).__name__ == "PieChart"
    assert ws.print_title_rows == "$1:$1"
    back = import_xlsx(data)
    assert back["sheets"][0]["freeze_rows"] == 1
    charts = back["sheets"][0]["charts"]
    assert len(charts) == 1 and charts[0]["kind"] == "pie"
    assert charts[0]["title"] == "Where the money goes"


def test_sheet_pdf_and_html_carry_charts_and_headers():
    from backend.document_export import export_document
    from backend.spreadsheet import serialize_workbook, spreadsheet_template
    wb = spreadsheet_template("marks")
    wb["sheets"][0]["cells"].update(
        {"B2": {"v": "90"}, "C2": {"v": "80"}, "D2": {"v": "100"}})
    content = serialize_workbook(wb)
    pdf = export_document("Marks sheet", content, "sheet", "pdf")
    assert pdf.data.startswith(b"%PDF")
    assert b"Page 1 of" in pdf.data and b"Student 1" in pdf.data
    assert b"Total marks" in pdf.data          # chart drawn
    assert b"842 595" in pdf.data              # wide sheet -> landscape
    html = export_document("Marks sheet", content, "sheet", "html")
    assert b"<svg" in html.data and b"Total marks" in html.data
    assert b"<th>Student</th>" in html.data


# -------------------------------------------------------------- sort/freeze
def test_sort_follows_formulas_and_keeps_blanks_last():
    from backend.spreadsheet import evaluate_workbook, sort_range
    wb = _wb({"A1": "Name", "B1": "Maths", "C1": "Total",
              "A2": "Zoya", "B2": "50", "C2": "=B2*2",
              "A3": "Aman", "B3": "90", "C3": "=B3*2",
              "A4": "Meera", "B4": "", "C4": "=IF(B4=\"\",\"\",B4*2)",
              "E1": "=C3"})  # outside ref to Aman's total
    out = sort_range(wb, 0, "A1:C4", key_col=2, descending=True)
    cells = out["sheets"][0]["cells"]
    assert cells["A2"]["v"] == "Aman" and cells["A3"]["v"] == "Zoya"
    assert cells["A4"]["v"] == "Meera"          # blank last, even desc
    values = evaluate_workbook(out)[0]
    assert values["C2"] == 180 and values["C3"] == 100  # own-row totals
    assert values["E1"] == 180                  # outside ref followed
    asc = sort_range(wb, 0, "A1:C4", key_col=1)
    assert asc["sheets"][0]["cells"]["A2"]["v"] == "Aman"


def test_empty_cell_comparisons_like_excel():
    from backend.spreadsheet import evaluate_workbook
    wb = _wb({"A1": "=IF(B1=\"\",\"blank\",\"filled\")", "A2": "=IF(5=\"\",1,2)",
              "A3": "=B1=0"})
    values = evaluate_workbook(wb)[0]
    assert values["A1"] == "blank"
    assert values["A2"] == 2
    assert values["A3"] is True


# ---------------------------------------------------------------- templates
def test_sheet_templates_compute_without_errors():
    from backend.spreadsheet import (
        TEMPLATE_NAMES,
        chart_data,
        evaluate_workbook,
        spreadsheet_template,
    )
    for name in TEMPLATE_NAMES:
        wb = spreadsheet_template(name)
        errors = [v for v in evaluate_workbook(wb)[0].values()
                  if isinstance(v, str) and v.startswith("#")]
        assert errors == [], (name, errors)
        assert wb["sheets"][0]["freeze_rows"] == 1
    marks = spreadsheet_template("marks")
    marks["sheets"][0]["cells"].update(
        {"B2": {"v": "90"}, "C2": {"v": "80"}, "D2": {"v": "100"}})
    values = evaluate_workbook(marks)[0]
    assert values["E2"] == 270 and values["G2"] == "A"
    assert chart_data(marks, 0, marks["sheets"][0]["charts"][0])["values"] \
        == [270]  # whole table charts its Total column
    inv = spreadsheet_template("inventory")
    inv["sheets"][0]["cells"].update({"B2": {"v": "3"}, "C2": {"v": "50"}})
    values = evaluate_workbook(inv)[0]
    assert values["D2"] == 150 and values["E2"] == "Order soon"
    assert values["D12"] == 150


# ------------------------------------------------------------------- slides
def test_new_slide_layouts():
    from backend.slide_deck import LAYOUTS, layout_blocks, parse_deck
    for layout in ("section", "quote", "comparison", "picture-left"):
        assert layout in LAYOUTS
        blocks = layout_blocks(layout, "Head", "• Point")
        assert blocks
        deck = {"sangam_slides": 1, "theme": "paper", "slides": [
            {"id": "s1", "layout": layout, "notes": "", "blocks": blocks}]}
        assert parse_deck(json.dumps(deck))["slides"][0]["layout"] == layout


def test_slide_handout_two_per_page_with_notes():
    from backend.document_export import DocumentExportError, export_document
    deck = {"sangam_slides": 1, "theme": "paper", "slides": [
        {"id": f"s{i}", "layout": "title", "notes": f"Note {i}",
         "blocks": [{"id": "b1", "kind": "text", "x": 8, "y": 30, "w": 84,
                     "h": 22, "text": f"Slide {i}", "size": 44,
                     "bold": True, "align": "center"}]}
        for i in range(1, 4)]}
    out = export_document("Talk", json.dumps(deck), "slides", "handout")
    assert out.filename == "Talk_handout.pdf"
    assert out.media_type == "application/pdf"
    assert out.data.count(b"/MediaBox [0 0 595 842]") == 2  # 3 slides, 2pp
    assert b"Note 1" in out.data and b"Slide 3" in out.data
    # Old markdown decks get a handout too; documents refuse honestly.
    md = export_document("Talk", "# One\n- a\n\n---\n\n# Two\n- b",
                         "slides", "handout")
    assert md.data.startswith(b"%PDF")
    try:
        export_document("Doc", "# Hi", "doc", "handout")
        raise AssertionError("handout for doc should refuse")
    except DocumentExportError as exc:
        assert "slides" in str(exc)


# ----------------------------------------------------------------- frontend
def test_frontend_office_surface():
    js = _ROOT / "mainfiles/frontend/js/features/create"
    grid = (js / "spreadsheet.js").read_text(encoding="utf-8")
    core = (js / "spreadsheet_core.js").read_text(encoding="utf-8")
    slides = (js / "slide_editor.js").read_text(encoding="utf-8")
    hub = (js / "hub.js").read_text(encoding="utf-8")
    for needle in ("Add chart from selection", "Freeze here", "Unfreeze",
                   "Sort A to Z", "Sort Z to A", "First row is a heading",
                   "Show all rows", "Print", "Remove chart"):
        assert needle in grid, needle
    for needle in ("chartData", "chartSvg", "sortRange", "sheetTemplate"):
        assert needle in core, needle
    assert "eval(" not in core and "Function(" not in core
    for needle in ("New part", "Quote", "Compare two ways",
                   "Picture and words", "Sangam artwork", "Add artwork"):
        assert needle in slides, needle
    for needle in ("Marks sheet", "Inventory", "Letter", "Leave application",
                   "Notice", "Resume", "Lesson slides",
                   "Project report slides", "Insert table",
                   "Handout (PDF, 2 slides a page)"):
        assert needle in hub, needle
    css = ((_ROOT / "mainfiles/frontend/css/style.css").read_text(encoding="utf-8")
           + (_ROOT / "mainfiles/frontend/css/surfaces.css").read_text(encoding="utf-8"))
    assert ".sheet-chart" in css and ".sheet-frozen" in css


def test_js_core_matches_python_office():
    """Browser chart/sort/template behaviour matches the backend."""
    script = """
import { sheetTemplate, chartData, chartSvg, sortRange, evaluateWorkbook,
  serializeWorkbook } from './mainfiles/frontend/js/features/create/spreadsheet_core.js';
const marks = sheetTemplate('marks');
marks.sheets[0].cells.B2 = {v:'90'}; marks.sheets[0].cells.C2 = {v:'80'};
marks.sheets[0].cells.D2 = {v:'100'};
const vals = evaluateWorkbook(marks)[0];
const chart = chartData(marks, 0, marks.sheets[0].charts[0]);
const svg = chartSvg({kind:'pie', title:'T <b>', labels:['A','B'], values:[3,1]});
const sorted = sortRange(JSON.parse(serializeWorkbook(marks)), 0, 'A1:G11', 5,
  {descending: true});
console.log(JSON.stringify({total: vals.E2, grade: vals.G2,
  chartValues: chart.values, svgEscaped: svg.includes('T &lt;b&gt;'),
  first: sorted.sheets[0].cells.A2.v,
  freeze: marks.sheets[0].freeze_rows}));
"""
    out = subprocess.run(["node", "--input-type=module", "-e", script],
                         check=False, cwd=_ROOT, capture_output=True,
                         text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    got = json.loads(out.stdout.strip().splitlines()[-1])
    assert got == {"total": 270, "grade": "A", "chartValues": [270],
                   "svgEscaped": True, "first": "Student 1", "freeze": 1}
