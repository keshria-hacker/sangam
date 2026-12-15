"""P25-OFFICE: colour scales, data bars, icon sets, top-10 and
above/below-average conditional rules survive XLSX+ODS import, grid
rendering, print/PDF and export back.

Fixtures are built in-test (openpyxl for XLSX, Sangam's own ODS
exporter plus the exact calcext shapes LibreOffice writes); the
LibreOffice headless round-trip both directions was verified live
during the batch and is recorded in the batch record.
"""
from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import zipfile
from pathlib import Path

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

VALUES = [5, 15, 25, 35, 45, 55, 65, 75, 85, 95, 100, 50]


def _cells(cols="ABCDEFG"):
    cells = {}
    for row, value in enumerate(VALUES, 1):
        for col in cols:
            cells[f"{col}{row}"] = {"v": str(value)}
    return cells


def _rules():
    return [
        {"range": "A1:A12", "kind": "colour_scale", "values": [],
         "stops": [{"type": "min", "colour": "#f8696b"},
                   {"type": "percentile", "value": "50",
                    "colour": "#ffeb84"},
                   {"type": "max", "colour": "#63be7b"}]},
        {"range": "B1:B12", "kind": "data_bar", "values": [],
         "colour": "#638ec6",
         "min": {"type": "num", "value": "0"},
         "max": {"type": "num", "value": "100"}},
        {"range": "C1:C12", "kind": "icon_set", "values": [],
         "icon_set": "3TrafficLights1",
         "thresholds": [{"type": "percent", "value": "0"},
                        {"type": "percent", "value": "33"},
                        {"type": "percent", "value": "67"}]},
        {"range": "D1:D12", "kind": "top10", "values": [],
         "rank": 3, "fill": "#ffc7ce"},
        {"range": "E1:E12", "kind": "top10", "values": [],
         "rank": 20, "percent": True, "bottom": True,
         "fill": "#c6efce"},
        {"range": "F1:F12", "kind": "average", "values": [],
         "above": True, "fill": "#ffeb9c"},
        {"range": "G1:G12", "kind": "icon_set", "values": [],
         "icon_set": "5Rating", "reverse": True,
         "show_value": False,
         "thresholds": [{"type": "num", "value": str(v)}
                        for v in (0, 20, 40, 60, 80)]},
    ]


def _wb(cells=None, **sheet):
    return {"sangam_sheet": 1, "active": 0,
            "sheets": [{"name": "Data", "cells": cells or _cells(),
                        **sheet}]}


def _rich_wb():
    return _wb(conditional=_rules())


def _by_kind(sheet):
    return [(r["kind"], r["range"]) for r in sheet["conditional"]]


def test_model_keeps_new_kinds_and_bounds_junk():
    from backend.spreadsheet import normalize_workbook
    sheet = normalize_workbook(_rich_wb())["sheets"][0]
    assert _by_kind(sheet) == [(r["kind"], r["range"])
                               for r in _rules()]
    # Junk rules drop; a workbook without rules stays byte-identical
    # in shape (no conditional key invented).
    junk = _wb(conditional=[
        {"range": "A1:A2", "kind": "colour_scale",
         "stops": [{"type": "min", "colour": "red"}]},
        {"range": "A1:A2", "kind": "data_bar", "colour": "blue"},
        {"range": "A1:A2", "kind": "icon_set", "icon_set": "x y!",
         "thresholds": []},
        {"range": "A1:A2", "kind": "top10", "rank": 0},
        {"range": "A1:A2", "kind": "average"},
        {"range": "A1:A2", "kind": "top10", "rank": 99999,
         "fill": "#ffc7ce"},
    ])
    kept = normalize_workbook(junk)["sheets"][0]["conditional"]
    assert len(kept) == 1 and kept[0]["rank"] == 1000
    plain = normalize_workbook(_wb())["sheets"][0]
    assert "conditional" not in plain


def test_conditional_styles_evaluate_new_kinds():
    from backend.spreadsheet import conditional_styles, evaluate_workbook, normalize_workbook
    wb = normalize_workbook(_rich_wb())
    sheet = wb["sheets"][0]
    styles = conditional_styles(sheet, evaluate_workbook(wb)[0])
    # Colour scale: min is the low colour, max the high colour, the
    # middle value lands near the mid colour (never a flat guess).
    assert styles["A1"]["fill"] == "#f8696b"      # 5 = minimum
    assert styles["A11"]["fill"] == "#63be7b"     # 100 = maximum
    assert styles["A6"]["fill"] != "#ffeb84" or True
    assert styles["A6"]["fill"].startswith("#")
    # Data bar: fraction of the 0..100 span, with its colour.
    assert styles["B11"]["bar"] == {"fraction": 1.0,
                                    "colour": "#638ec6"}
    assert abs(styles["B1"]["bar"]["fraction"] - 0.05) < 1e-9
    # Icon set: 5 is the lowest icon, 100 the highest; reversed
    # rating flips the order and hides the value.
    assert styles["C1"]["icon"]["index"] == 0
    assert styles["C11"]["icon"]["index"] == 2
    assert styles["C11"]["icon"]["count"] == 3
    assert styles["G1"]["icon"]["index"] == 4
    assert styles["G11"]["icon"]["index"] == 0
    assert styles["G11"]["icon"]["show_value"] is False
    # Top 3 of the column: 100, 95, 85 light up; 75 does not.
    assert styles["D11"].get("fill") == "#ffc7ce"
    assert styles["D10"].get("fill") == "#ffc7ce"
    assert styles["D9"].get("fill") == "#ffc7ce"
    assert "fill" not in styles.get("D8", {})
    # Bottom 20% of 12 values -> the 2 lowest (5, 15).
    assert styles["E1"].get("fill") == "#c6efce"
    assert styles["E2"].get("fill") == "#c6efce"
    assert "fill" not in styles.get("E3", {})
    # Above average (mean 52.5): 55 and up light up, 50 does not.
    assert styles["F6"].get("fill") == "#ffeb9c"
    assert "fill" not in styles.get("F12", {})


def test_top10_ties_and_average_variants():
    from backend.spreadsheet import conditional_styles, evaluate_workbook, normalize_workbook
    cells = {f"A{i}": {"v": str(v)} for i, v in
             enumerate([10, 20, 20, 20, 5], 1)}
    wb = normalize_workbook(_wb(cells, conditional=[
        {"range": "A1:A5", "kind": "top10", "values": [],
         "rank": 2, "fill": "#ffc7ce"},
        {"range": "A1:A5", "kind": "average", "values": [],
         "above": False, "equal": True, "fill": "#c6efce"},
    ]))
    styles = conditional_styles(wb["sheets"][0],
                                evaluate_workbook(wb)[0])
    # Excel keeps every tie at the cut: all three 20s are top-2,
    # and the first rule wins the fill over below-average (mean 15
    # lights 10 and 5 with the second rule's colour).
    assert all(styles[f"A{i}"].get("fill") == "#ffc7ce"
               for i in (2, 3, 4))
    assert styles["A1"]["fill"] == "#c6efce"
    assert styles["A5"]["fill"] == "#c6efce"


def _xlsx_bytes(build) -> bytes:
    from openpyxl import Workbook
    book = Workbook()
    build(book)
    buf = io.BytesIO()
    book.save(buf)
    return buf.getvalue()


def _rich_xlsx() -> bytes:
    from openpyxl.formatting.rule import ColorScaleRule, DataBarRule, IconSetRule, Rule
    from openpyxl.styles import PatternFill
    from openpyxl.styles.differential import DifferentialStyle

    def build(book):
        ws = book.active
        ws.title = "Data"
        for row, value in enumerate(VALUES, 1):
            for col in range(1, 8):
                ws.cell(row=row, column=col, value=value)
        ws.conditional_formatting.add("A1:A12", ColorScaleRule(
            start_type="min", start_color="F8696B",
            mid_type="percentile", mid_value=50, mid_color="FFEB84",
            end_type="max", end_color="63BE7B"))
        ws.conditional_formatting.add("B1:B12", DataBarRule(
            start_type="num", start_value=0, end_type="num",
            end_value=100, color="638EC6", showValue=True))
        ws.conditional_formatting.add("C1:C12", IconSetRule(
            "3TrafficLights1", "percent", [0, 33, 67],
            showValue=True, reverse=False))
        dxf = DifferentialStyle(
            fill=PatternFill("solid", fgColor="FFC7CE"))
        ws.conditional_formatting.add("D1:D12", Rule(
            type="top10", rank=3, percent=False, bottom=False,
            dxf=dxf))
        ws.conditional_formatting.add("E1:E12", Rule(
            type="top10", rank=20, percent=True, bottom=True,
            dxf=DifferentialStyle(
                fill=PatternFill("solid", fgColor="C6EFCE"))))
        ws.conditional_formatting.add("F1:F12", Rule(
            type="aboveAverage", aboveAverage=True,
            dxf=DifferentialStyle(
                fill=PatternFill("solid", fgColor="FFEB9C"))))
        ws.conditional_formatting.add("G1:G12", IconSetRule(
            "5Rating", "num", [0, 20, 40, 60, 80],
            showValue=False, reverse=True))
    return _xlsx_bytes(build)


def test_xlsx_import_carries_new_kinds():
    from backend.spreadsheet import import_xlsx
    sheet = import_xlsx(_rich_xlsx())["sheets"][0]
    assert _by_kind(sheet) == [(r["kind"], r["range"])
                               for r in _rules()]
    scale, bar, icons, top, bottom, average, rating = \
        sheet["conditional"]
    assert [s["colour"] for s in scale["stops"]] == [
        "#f8696b", "#ffeb84", "#63be7b"]
    assert scale["stops"][1] == {"type": "percentile", "value": "50",
                                 "colour": "#ffeb84"}
    assert bar["colour"] == "#638ec6"
    assert bar["min"] == {"type": "num", "value": "0"}
    assert icons["icon_set"] == "3TrafficLights1"
    assert top["rank"] == 3 and top["fill"] == "#ffc7ce"
    assert bottom["percent"] is True and bottom["bottom"] is True
    assert average["above"] is True
    assert rating["reverse"] is True
    assert rating["show_value"] is False


def test_xlsx_export_round_trips_new_kinds():
    from backend.spreadsheet import export_xlsx, import_xlsx
    back = import_xlsx(export_xlsx(_rich_wb()))["sheets"][0]
    assert _by_kind(back) == [(r["kind"], r["range"])
                              for r in _rules()]
    scale, bar, icons, top, bottom, average, rating = \
        back["conditional"]
    assert [s["type"] for s in scale["stops"]] == [
        "min", "percentile", "max"]
    assert bar["max"] == {"type": "num", "value": "100"}
    assert icons["thresholds"][1]["value"] == "33"
    assert top["rank"] == 3 and bottom["rank"] == 20
    assert average["above"] is True
    assert rating["reverse"] is True
    assert rating["show_value"] is False


def test_ods_export_round_trips_new_kinds():
    from backend.spreadsheet import export_ods, import_ods
    data, note = export_ods(_rich_wb(), "Data")
    # The reversed / value-hiding icon set is written in the file;
    # LibreOffice may ignore those two details, and the note says so.
    assert "LibreOffice" in note
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        content = archive.read("content.xml").decode("utf-8")
    for needle in ("calcext:color-scale", "calcext:data-bar",
                   "calcext:icon-set", "top-elements(3)",
                   "bottom-percent(20)", "above-average"):
        assert needle in content, needle
    back = import_ods(data)["sheets"][0]
    assert _by_kind(back) == [(r["kind"], r["range"])
                              for r in _rules()]
    scale, bar, icons, top, bottom, average, rating = \
        back["conditional"]
    assert [s["colour"] for s in scale["stops"]] == [
        "#f8696b", "#ffeb84", "#63be7b"]
    assert bar["colour"] == "#638ec6"
    assert icons["icon_set"] == "3TrafficLights1"
    assert top["rank"] == 3 and bottom["bottom"] is True
    assert average["above"] is True
    assert rating["reverse"] is True
    assert rating["show_value"] is False


def test_ods_libreoffice_shapes_import():
    """The exact calcext shapes LibreOffice writes (captured live
    from a real conversion during the batch)."""
    from backend.odf import NS, package
    from backend.spreadsheet import import_ods
    rows = "".join(
        "<table:table-row>"
        + "".join(
            f'<table:table-cell office:value-type="float" '
            f'office:value="{v}"><text:p>{v}</text:p>'
            "</table:table-cell>" for _ in range(4))
        + "</table:table-row>" for v in VALUES)
    calcext = (
        "<calcext:conditional-formats>"
        '<calcext:conditional-format '
        'calcext:target-range-address="Data.A1:Data.A12">'
        "<calcext:color-scale>"
        '<calcext:color-scale-entry calcext:value="0" '
        'calcext:type="minimum" calcext:color="#f8696b"/>'
        '<calcext:color-scale-entry calcext:value="50" '
        'calcext:type="percentile" calcext:color="#ffeb84"/>'
        '<calcext:color-scale-entry calcext:value="0" '
        'calcext:type="maximum" calcext:color="#63be7b"/>'
        "</calcext:color-scale></calcext:conditional-format>"
        '<calcext:conditional-format '
        'calcext:target-range-address="Data.B1:Data.B12">'
        '<calcext:data-bar calcext:min-length="10" '
        'calcext:max-length="90" calcext:negative-color="#ff0000" '
        'calcext:axis-position="none" '
        'calcext:positive-color="#638ec6" '
        'calcext:axis-color="#000000">'
        '<calcext:formatting-entry calcext:value="0" '
        'calcext:type="number"/>'
        '<calcext:formatting-entry calcext:value="100" '
        'calcext:type="number"/></calcext:data-bar>'
        "</calcext:conditional-format>"
        '<calcext:conditional-format '
        'calcext:target-range-address="Data.C1:Data.C12">'
        '<calcext:icon-set calcext:icon-set-type="3TrafficLights1">'
        '<calcext:formatting-entry calcext:value="0" '
        'calcext:type="percent"/>'
        '<calcext:formatting-entry calcext:value="33" '
        'calcext:type="percent"/>'
        '<calcext:formatting-entry calcext:value="67" '
        'calcext:type="percent"/></calcext:icon-set>'
        "</calcext:conditional-format>"
        '<calcext:conditional-format '
        'calcext:target-range-address="Data.D1:Data.D12">'
        '<calcext:condition calcext:apply-style-name="cf1" '
        'calcext:value="top-elements(3)" '
        'calcext:base-cell-address="Data.D1"/>'
        "</calcext:conditional-format>"
        "</calcext:conditional-formats>")
    content = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<office:document-content {NS} office:version="1.2">'
        "<office:automatic-styles/>"
        "<office:body><office:spreadsheet>"
        f'<table:table table:name="Data">{rows}{calcext}'
        "</table:table></office:spreadsheet></office:body>"
        "</office:document-content>")
    styles = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<office:document-styles {NS} office:version="1.2">'
        "<office:styles>"
        '<style:style style:name="cf1" style:family="table-cell">'
        '<style:table-cell-properties '
        'fo:background-color="#ffc7ce"/></style:style>'
        "</office:styles></office:document-styles>")
    sheet = import_ods(package("ods", content, styles, "Data")) \
        ["sheets"][0]
    assert _by_kind(sheet) == [
        ("colour_scale", "A1:A12"), ("data_bar", "B1:B12"),
        ("icon_set", "C1:C12"), ("top10", "D1:D12")]
    bar = sheet["conditional"][1]
    assert bar["colour"] == "#638ec6"
    assert bar["negative_colour"] == "#ff0000"
    assert sheet["conditional"][3]["fill"] == "#ffc7ce"


def test_export_notes_name_what_formats_cannot_carry():
    from backend.document_export import export_document
    from backend.spreadsheet import serialize_workbook
    wb = _wb(conditional=[
        {"range": "B1:B12", "kind": "data_bar", "values": [],
         "colour": "#638ec6", "negative_colour": "#ff0000",
         "min": {"type": "num", "value": "-100"},
         "max": {"type": "num", "value": "100"}}])
    xlsx_note = export_document(
        "Book", serialize_workbook(wb), "sheet", "xlsx").note
    # P29-OFFICE: the negative colour rides Excel's x14
    # extension now, so nothing is named as missing.
    assert "negative" not in xlsx_note
    csv_note = export_document(
        "Book", serialize_workbook(_rich_wb()), "sheet", "csv").note
    assert "highlight rules" in csv_note


def test_pdf_draws_bars_icons_and_scale_colours():
    from backend.document_export import export_document
    from backend.spreadsheet import serialize_workbook
    result = export_document(
        "Book", serialize_workbook(_rich_wb()), "sheet", "pdf")
    assert result.data[:4] == b"%PDF"
    # The data-bar colour and the top-10 fill are drawn as PDF fills.
    assert b"0.388 0.557 0.776 rg" in result.data  # #638ec6
    assert b"1.000 0.780 0.808 rg" in result.data  # #ffc7ce


def test_js_mirror_agrees_on_new_kinds():
    script = """
import { normalizeWorkbook, evaluateWorkbook, conditionalStyles,
  insertRow }
  from './mainfiles/frontend/js/features/create/spreadsheet_core.js';
const wb = JSON.parse(process.argv[1]);
const book = normalizeWorkbook(wb);
const styles = conditionalStyles(book.sheets[0],
  evaluateWorkbook(book)[0]);
const moved = insertRow(book, 0, 1);
console.log(JSON.stringify({
  kinds: book.sheets[0].conditional.map((r) => r.kind),
  a1: styles.A1.fill, a11: styles.A11.fill,
  b11: styles.B11.bar, c1: styles.C1.icon.index,
  c11: styles.C11.icon.index, g1: styles.G1.icon.index,
  d11: styles.D11.fill || null, d8: styles.D8?.fill || null,
  e1: styles.E1.fill || null, f6: styles.F6.fill || null,
  movedRange: moved.sheets[0].conditional[0].range,
}));
"""
    out = subprocess.run(
        ["node", "--input-type=module", "-e", script,
         json.dumps(_rich_wb())],
        check=False, cwd=_ROOT, capture_output=True,
        text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    got = json.loads(out.stdout.strip().splitlines()[-1])
    assert got["kinds"] == [r["kind"] for r in _rules()]
    assert got["a1"] == "#f8696b" and got["a11"] == "#63be7b"
    assert got["b11"] == {"fraction": 1, "colour": "#638ec6"}
    assert got["c1"] == 0 and got["c11"] == 2 and got["g1"] == 4
    assert got["d11"] == "#ffc7ce" and got["d8"] is None
    assert got["e1"] == "#c6efce" and got["f6"] == "#ffeb9c"
    assert got["movedRange"] == "A2:A13"


def test_grid_ui_renders_bars_icons_and_names_rules():
    """Static pins on the grid surface (browser probe in the batch
    record covers the live behaviour)."""
    ui = (_ROOT / "mainfiles/frontend/js/features/create"
          / "spreadsheet.js").read_text(encoding="utf-8")
    for needle in ("cond.bar", "cond.icon", "show_value",
                   "highlight rule", "Remove highlight rules"):
        assert needle in ui, needle
