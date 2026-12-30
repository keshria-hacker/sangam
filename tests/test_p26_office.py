"""P26-OFFICE: highlight-rule authoring + theme colours on import.

Users could import/view/remove conditional formatting (P24/P25) but
not create or edit a rule. These tests pin the plain-language rule
builder both engines share, create/edit/delete through the model,
grid/print/PDF enforcement, XLSX+ODS round-trip of authored rules,
and XLSX theme+tint colour resolution (the P25 leftover).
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


def _wb(cells=None, **sheet):
    if cells is None:
        cells = {f"A{i}": {"v": str(v)} for i, v in
                 enumerate([5, 50, 95, 50, 120], 1)}
        cells.update({f"B{i}": {"v": t} for i, t in enumerate(
            ["Paid", "Pending", "Paid late", "Paid", "Due"], 1)})
    return {"sangam_sheet": 1, "active": 0,
            "sheets": [{"name": "Marks", "cells": cells, **sheet}]}


def _specs():
    return [
        {"range": "A1:A5", "kind": "cell_is", "operator": "greater_than",
         "value": "90", "fill": "#ffc7ce", "font": "#9c0006",
         "bold": True},
        {"range": "A1:A5", "kind": "cell_is", "operator": "between",
         "value": "40", "value2": "60", "fill": "#ffeb9c"},
        {"range": "B1:B5", "kind": "text", "operator": "contains",
         "value": "paid", "fill": "#c6efce"},
        {"range": "A1:A5", "kind": "duplicate", "fill": "#ddebf7"},
        {"range": "A1:A5", "kind": "top10", "rank": 2,
         "fill": "#f4b084"},
        {"range": "A1:A5", "kind": "top10", "rank": 20,
         "percent": True, "bottom": True, "fill": "#d9d9d9"},
        {"range": "A1:A5", "kind": "average", "above": True,
         "fill": "#fff2cc"},
        {"range": "A1:A5", "kind": "colour_scale",
         "lowColour": "#f8696b", "midColour": "#ffeb84",
         "useMid": True, "highColour": "#63be7b"},
        {"range": "A1:A5", "kind": "data_bar", "barColour": "#638ec6",
         "negativeColour": "#ff0000", "showValue": True},
        {"range": "B1:B5", "kind": "unique", "fill": "#e2efda"},
    ]


def test_builder_makes_every_simple_kind():
    from backend.spreadsheet import conditional_rule_from_spec, normalize_workbook
    rules = []
    for spec in _specs():
        built = conditional_rule_from_spec(spec)
        assert "error" not in built, (spec, built)
        rules.append(built["rule"])
    sheet = normalize_workbook(_wb(conditional=rules))["sheets"][0]
    assert [r["kind"] for r in sheet["conditional"]] == [
        s["kind"] for s in _specs()]
    cell_is, between, text = sheet["conditional"][:3]
    assert cell_is["values"] == ["90"] and cell_is["bold"] is True
    assert between["values"] == ["40", "60"]
    assert text["operator"] == "contains"
    scale = sheet["conditional"][7]
    assert [s["type"] for s in scale["stops"]] == [
        "min", "percentile", "max"]
    bar = sheet["conditional"][8]
    assert bar["min"] == {"type": "min"}
    assert bar["negative_colour"] == "#ff0000"


def test_builder_refuses_plainly():
    from backend.spreadsheet import conditional_rule_from_spec
    cases = [
        ({"range": "nope", "kind": "duplicate", "fill": "#ffc7ce"},
         "range"),
        ({"range": "A1:Z5000", "kind": "duplicate",
          "fill": "#ffc7ce"}, "10,000"),
        ({"range": "A1:A5", "kind": "cell_is",
          "operator": "greater_than", "value": "",
          "fill": "#ffc7ce"}, "value"),
        ({"range": "A1:A5", "kind": "cell_is", "operator": "between",
          "value": "60", "value2": "40", "fill": "#ffc7ce"},
         "smaller"),
        ({"range": "A1:A5", "kind": "text", "operator": "contains",
          "value": "  ", "fill": "#ffc7ce"}, "text"),
        ({"range": "A1:A5", "kind": "top10", "rank": 0,
          "fill": "#ffc7ce"}, "how many"),
        ({"range": "A1:A5", "kind": "top10", "rank": 120,
          "percent": True, "fill": "#ffc7ce"}, "percent"),
        ({"range": "A1:A5", "kind": "duplicate"}, "colour"),
        # P27-OFFICE made formula/icon rules authorable; an
        # unknown kind is still refused plainly.
        ({"range": "A1:A5", "kind": "bogus", "value": "=A1>1",
          "fill": "#ffc7ce"}, "simple editor"),
        ({"range": "A1:A5", "kind": "colour_scale",
          "lowColour": "red", "highColour": "#63be7b"}, "colour"),
    ]
    for spec, needle in cases:
        built = conditional_rule_from_spec(spec)
        assert needle in built.get("error", ""), (spec, built)


def test_builder_quotes_text_and_keeps_dates():
    from backend.spreadsheet import conditional_rule_from_spec
    text = conditional_rule_from_spec({
        "range": "B1:B5", "kind": "cell_is", "operator": "equal",
        "value": 'Say "hi"', "fill": "#ffc7ce"})["rule"]
    assert text["values"] == ['"Say ""hi"""']
    when = conditional_rule_from_spec({
        "range": "A1:A5", "kind": "cell_is", "operator": "less_than",
        "value": "2026-01-31", "fill": "#ffc7ce"})["rule"]
    assert when["values"] == ["2026-01-31"]


def test_authored_rules_enforce_in_styles_and_describe_plainly():
    from backend.spreadsheet import (
        conditional_description,
        conditional_rule_from_spec,
        conditional_styles,
        evaluate_workbook,
        normalize_workbook,
    )
    rules = [conditional_rule_from_spec(s)["rule"] for s in _specs()]
    wb = normalize_workbook(_wb(conditional=rules))
    sheet = wb["sheets"][0]
    styles = conditional_styles(sheet, evaluate_workbook(wb)[0])
    # First matching rule wins per property: A5 (120) is >90, so the
    # first rule's fill, not the top-2 / average / scale colours.
    assert styles["A5"]["fill"] == "#ffc7ce"
    assert styles["A5"]["bold"] is True
    # B3 "Paid late" contains paid.
    assert styles["B3"]["fill"] == "#c6efce"
    descriptions = [conditional_description(r)
                    for r in sheet["conditional"]]
    assert "greater than 90" in descriptions[0]
    assert "between 40 and 60" in descriptions[1]
    assert "containing" in descriptions[2] and "paid" in descriptions[2]
    assert "duplicate" in descriptions[3]
    assert "top 2" in descriptions[4]
    assert "bottom 20%" in descriptions[5]
    assert "above average" in descriptions[6]
    assert "colour scale" in descriptions[7]
    assert "data bars" in descriptions[8]


def test_create_edit_delete_through_model():
    from backend.spreadsheet import (
        conditional_rule_from_spec,
        delete_conditional_rule,
        normalize_workbook,
        upsert_conditional_rule,
    )
    wb = normalize_workbook(_wb())
    first = conditional_rule_from_spec(_specs()[0])["rule"]
    wb = upsert_conditional_rule(wb, 0, first)
    assert len(wb["sheets"][0]["conditional"]) == 1
    second = conditional_rule_from_spec(_specs()[2])["rule"]
    wb = upsert_conditional_rule(wb, 0, second)
    # A newly added rule goes first, so it is not hidden behind an
    # older rule covering the same cells (Excel's priority order).
    assert [r["kind"] for r in wb["sheets"][0]["conditional"]] == [
        "text", "cell_is"]
    edited = conditional_rule_from_spec({
        **_specs()[0], "value": "100", "fill": "#c6efce"})["rule"]
    wb = upsert_conditional_rule(wb, 0, edited, index=1)
    kept = wb["sheets"][0]["conditional"]
    assert kept[1]["values"] == ["100"]
    assert kept[1]["fill"] == "#c6efce"
    assert kept[0]["kind"] == "text"  # edit keeps its place
    wb = delete_conditional_rule(wb, 0, 0)
    assert [r["kind"] for r in wb["sheets"][0]["conditional"]] == [
        "cell_is"]
    wb = delete_conditional_rule(wb, 0, 0)
    assert "conditional" not in wb["sheets"][0]


def test_rule_cap_refuses_instead_of_dropping():
    import pytest
    from backend.spreadsheet import (
        SpreadsheetError,
        conditional_rule_from_spec,
        normalize_workbook,
        upsert_conditional_rule,
    )
    rule = conditional_rule_from_spec(_specs()[0])["rule"]
    wb = normalize_workbook(_wb(conditional=[dict(rule)] * 100))
    with pytest.raises(SpreadsheetError, match="100"):
        upsert_conditional_rule(wb, 0, rule)


def test_authored_rules_round_trip_xlsx_and_ods():
    from backend.spreadsheet import (
        conditional_rule_from_spec,
        export_ods,
        export_xlsx,
        import_ods,
        import_xlsx,
        normalize_workbook,
    )
    rules = [conditional_rule_from_spec(s)["rule"]
             for s in _specs()]
    wb = normalize_workbook(_wb(conditional=rules))
    for back in (import_xlsx(export_xlsx(wb)),
                 import_ods(export_ods(wb, "Marks")[0])):
        got = back["sheets"][0]["conditional"]
        assert [(r["kind"], r["range"]) for r in got] == [
            (r["kind"], r["range"]) for r in rules]
        assert got[0]["fill"] == "#ffc7ce"
        assert got[0]["values"] == ["90"]
        assert got[2]["values"] == ["paid"]
        assert got[7]["stops"][0]["colour"] == "#f8696b"
        assert got[8]["colour"] == "#638ec6"


def test_pdf_and_print_carry_authored_fill():
    from backend.document_export import export_document
    from backend.spreadsheet import conditional_rule_from_spec, serialize_workbook
    rule = conditional_rule_from_spec(_specs()[0])["rule"]
    result = export_document(
        "Marks", serialize_workbook(_wb(conditional=[rule])),
        "sheet", "pdf")
    assert result.data[:4] == b"%PDF"
    assert b"1.000 0.780 0.808 rg" in result.data  # #ffc7ce


def _theme_xlsx() -> bytes:
    """An XLSX whose conditional fill/font and colour-scale stops use
    theme colours with tints, as Excel writes them."""
    from openpyxl import Workbook
    from openpyxl.formatting.rule import ColorScaleRule, Rule
    from openpyxl.styles import Font, PatternFill
    from openpyxl.styles.colors import Color
    from openpyxl.styles.differential import DifferentialStyle
    book = Workbook()
    ws = book.active
    ws.title = "Marks"
    for row, value in enumerate([5, 50, 95], 1):
        ws.cell(row=row, column=1, value=value)
        ws.cell(row=row, column=2, value=value)
    # Theme 4 = accent1 (4F81BD in the theme openpyxl writes),
    # tint 0.4 lightens it; theme 1 = dk1 (000000), tint -0.5
    # stays black; scale stops theme 5 (accent2 C0504D) tint 0 and
    # theme 9 (accent6 F79646) tint 0.6.
    dxf = DifferentialStyle(
        fill=PatternFill("solid", fgColor=Color(theme=4, tint=0.4)),
        font=Font(color=Color(theme=1, tint=-0.5), bold=True))
    ws.conditional_formatting.add("A1:A3", Rule(
        type="cellIs", operator="greaterThan", formula=["90"],
        dxf=dxf))
    ws.conditional_formatting.add("B1:B3", ColorScaleRule(
        start_type="min", start_color=Color(theme=5),
        end_type="max", end_color=Color(theme=9, tint=0.6)))
    buf = io.BytesIO()
    book.save(buf)
    return buf.getvalue()


def test_theme_colours_resolve_on_xlsx_import():
    from backend.spreadsheet import import_xlsx
    sheet = import_xlsx(_theme_xlsx())["sheets"][0]
    cell_is, scale = sheet["conditional"]
    # accent1 4F81BD tinted +0.4 (Excel HSL luminance rule;
    # 95B3D7 is Excel's own "lighter 40%" for this accent).
    assert cell_is["fill"] == "#95b3d7", cell_is
    assert cell_is["font"] == "#000000"
    assert cell_is["bold"] is True
    assert scale["stops"][0]["colour"] == "#c0504d"
    # F79646 lighter 60% in Excel's palette.
    assert scale["stops"][1]["colour"] == "#fcd5b5", scale


def test_custom_theme_in_file_wins_over_default():
    """The workbook's own theme part is read, not assumed."""
    data = _theme_xlsx()
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        names = archive.namelist()
        parts = {n: archive.read(n) for n in names}
    theme = [n for n in names if n.endswith("theme/theme1.xml")]
    assert theme, names
    xml = parts[theme[0]].decode("utf-8")
    # Recolour accent1 to pure red in the file's own theme.
    assert "4F81BD" in xml
    parts[theme[0]] = xml.replace("4F81BD", "FF0000").encode("utf-8")
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, blob in parts.items():
            archive.writestr(name, blob)
    from backend.spreadsheet import import_xlsx
    sheet = import_xlsx(out.getvalue())["sheets"][0]
    # FF0000 tint +0.4 -> FF6666.
    assert sheet["conditional"][0]["fill"] == "#ff6666"


def test_js_mirror_builds_edits_and_describes_the_same():
    script = """
import { buildConditionalRule, conditionalRuleSpec,
  conditionalDescription, upsertConditionalRule,
  deleteConditionalRule, normalizeWorkbook, evaluateWorkbook,
  conditionalStyles }
  from './mainfiles/frontend/js/features/create/spreadsheet_core.js';
const specs = JSON.parse(process.argv[1]);
const built = specs.map((s) => buildConditionalRule(s));
const bad = buildConditionalRule({range: 'A1:Z5000',
  kind: 'duplicate', fill: '#ffc7ce'});
const formula = buildConditionalRule({range: 'A1:A5',
  kind: 'formula', value: '=A1>1', fill: '#ffc7ce'});
let wb = normalizeWorkbook(JSON.parse(process.argv[2]));
wb = upsertConditionalRule(wb, 0, built[0].rule);
wb = upsertConditionalRule(wb, 0, built[2].rule);
const edited = buildConditionalRule({...specs[0], value: '100'});
wb = upsertConditionalRule(wb, 0, edited.rule, 1);
const styles = conditionalStyles(wb.sheets[0],
  evaluateWorkbook(wb)[0]);
const specBack = conditionalRuleSpec(wb.sheets[0].conditional[1]);
const iconSpec = conditionalRuleSpec({range: 'A1:A5',
  kind: 'icon_set', values: [], icon_set: '3TrafficLights1',
  thresholds: [{type: 'percent', value: '0'},
    {type: 'percent', value: '50'}]});
wb = deleteConditionalRule(wb, 0, 0);
console.log(JSON.stringify({
  kinds: built.map((b) => b.rule?.kind || b.error),
  bad: bad.error, formula: formula.rule?.kind || formula.error,
  order: wb.sheets[0].conditional.map((r) => r.kind),
  editedValues: specBack.value, iconSpec,
  a5: styles.A5?.fill || null, b3: styles.B3?.fill || null,
  desc: built.map((b) => conditionalDescription(b.rule)),
}));
"""
    out = subprocess.run(
        ["node", "--input-type=module", "-e", script,
         json.dumps(_specs()), json.dumps(_wb())],
        check=False, cwd=_ROOT, capture_output=True, text=True,
        timeout=60)
    assert out.returncode == 0, out.stderr
    got = json.loads(out.stdout.strip().splitlines()[-1])
    assert got["kinds"] == [s["kind"] for s in _specs()]
    assert "10,000" in got["bad"]
    assert got["formula"] == "formula"  # authorable since P27
    assert got["order"] == ["cell_is"]
    assert got["editedValues"] == "100"
    assert got["iconSpec"] is None
    # A5=120 > 100 edited rule; B3 contains paid.
    assert got["a5"] == "#ffc7ce" and got["b3"] == "#c6efce"
    assert "greater than 90" in got["desc"][0]
    assert "containing" in got["desc"][2]


def test_grid_ui_offers_plain_rule_authoring():
    ui = (_ROOT / "mainfiles/frontend/js/features/create"
          / "spreadsheet.js").read_text(encoding="utf-8")
    for needle in ("Highlight rules", "Add rule", "Save rule",
                   "Duplicate values", "Colour scale", "Data bars",
                   "buildConditionalRule", "data-rule-edit",
                   "data-rule-delete", "simple editor"):
        assert needle in ui, needle
    # No new CSS: the panel reuses toolbar/button/input classes, so
    # the first-load budget cannot move.
    css = (_ROOT / "mainfiles/frontend/css/style.css").read_text(
        encoding="utf-8")
    assert "sheet-rules" not in css
