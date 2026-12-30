"""P29-OFFICE: colour-scale stops and data-bar bounds are
authorable/editable in plain words (lowest/highest, number,
percent, percentile, formula), imported custom bounds edit
without flattening, and data-bar axis/negative/fading detail
round-trips XLSX (x14) and ODS with honest notes where a format
cannot carry it.

Closes the Phase 28 leftover. Sibling gaps found by probing:
a data bar's negative colour and axis were dropped on XLSX
export and never read from Excel's x14 extension on import;
axis position and bar lengths made a rule uneditable and were
ignored when drawing; a middle-axis bar drew positive bars from
the left edge.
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


def _wb(rules=(), cells=None):
    if cells is None:
        cells = {f"A{i}": {"v": str(v)} for i, v in
                 enumerate([-50, 0, 25, 50, 100], 1)}
        cells.update({"D1": {"v": "0"}, "D2": {"v": "100"}})
    sheet = {"name": "Data", "cells": cells}
    if rules:
        sheet["conditional"] = list(rules)
    return {"sangam_sheet": 1, "active": 0, "sheets": [sheet]}


SCALE_SPEC = {
    "range": "A1:A5", "kind": "colour_scale",
    "lowColour": "#f8696b", "lowType": "num", "lowValue": "0",
    "useMid": True, "midColour": "#ffeb84",
    "midType": "formula", "midValue": "=$D$2/2",
    "highColour": "#63be7b", "highType": "percent",
    "highValue": "90"}
BAR_SPEC = {
    "range": "A1:A5", "kind": "data_bar", "barColour": "#638ec6",
    "negativeColour": "#ff0000",
    "barMinType": "formula", "barMinValue": "=$D$1-50",
    "barMaxType": "percentile", "barMaxValue": "95",
    "axisPosition": "middle", "axisColour": "#123456",
    "gradient": True, "minLength": "5", "maxLength": "95",
    "showValue": False}


def test_colour_scale_custom_bounds_author_and_evaluate():
    from backend.spreadsheet import (
        conditional_description,
        conditional_rule_from_spec,
        conditional_styles,
        evaluate_workbook,
        normalize_workbook,
    )
    built = conditional_rule_from_spec(SCALE_SPEC)
    assert "error" not in built, built
    assert built["rule"]["stops"] == [
        {"type": "num", "value": "0", "colour": "#f8696b"},
        {"type": "formula", "value": "$D$2/2", "colour": "#ffeb84"},
        {"type": "percent", "value": "90", "colour": "#63be7b"}]
    wb = normalize_workbook(_wb([built["rule"]]))
    styles = conditional_styles(wb["sheets"][0],
                                evaluate_workbook(wb)[0], wb)
    # 0 is the low colour, 50 the formula midpoint, 100 past the
    # 90-percent stop (85) is the high colour.
    assert styles["A2"]["fill"] == "#f8696b"
    assert styles["A4"]["fill"] == "#ffeb84"
    assert styles["A5"]["fill"] == "#63be7b"
    words = conditional_description(built["rule"])
    assert "colour scale" in words and "0" in words, words
    # Two-colour scale with percentile/number bounds, and the
    # old spec shape (no bound fields) still means min/50/max.
    two = conditional_rule_from_spec({
        "range": "A1:A5", "kind": "colour_scale",
        "lowColour": "#f8696b", "lowType": "percentile",
        "lowValue": "10", "useMid": False,
        "highColour": "#63be7b", "highType": "num",
        "highValue": "80"})
    assert [s["type"] for s in two["rule"]["stops"]] == [
        "percentile", "num"]
    old = conditional_rule_from_spec({
        "range": "A1:A5", "kind": "colour_scale",
        "lowColour": "#f8696b", "useMid": True,
        "midColour": "#ffeb84", "highColour": "#63be7b"})
    assert [(s["type"], s.get("value")) for s in old["rule"]["stops"]] == [
        ("min", None), ("percentile", "50"), ("max", None)]


def test_data_bar_custom_bounds_axis_and_fading_author():
    from backend.spreadsheet import (
        conditional_description,
        conditional_rule_from_spec,
        conditional_styles,
        evaluate_workbook,
        normalize_workbook,
    )
    built = conditional_rule_from_spec(BAR_SPEC)
    assert "error" not in built, built
    rule = built["rule"]
    assert rule["min"] == {"type": "formula", "value": "$D$1-50"}
    assert rule["max"] == {"type": "percentile", "value": "95"}
    assert rule["axis_position"] == "middle"
    assert rule["axis_colour"] == "#123456"
    assert rule["gradient"] is True
    assert rule["min_length"] == 5 and rule["max_length"] == 95
    assert rule["negative_colour"] == "#ff0000"
    assert rule["show_value"] is False
    wb = normalize_workbook(_wb([rule]))
    styles = conditional_styles(wb["sheets"][0],
                                evaluate_workbook(wb)[0], wb)
    # Middle axis: -50 fills the left half in the negative
    # colour, 100 the right half; the bar carries its drawing
    # detail (axis, fading, lengths) for grid and print.
    neg = styles["A1"]["bar"]
    assert neg["fraction"] == -1.0 and neg["colour"] == "#ff0000"
    assert neg["axis"] == "middle" and neg["gradient"] is True
    assert neg["min_length"] == 5 and neg["max_length"] == 95
    assert styles["A5"]["bar"]["fraction"] == 1.0
    assert "data bars" in conditional_description(rule)
    # Old spec shape still means lowest-to-highest, no extras.
    old = conditional_rule_from_spec({
        "range": "A1:A5", "kind": "data_bar",
        "barColour": "#638ec6", "showValue": True})
    assert old["rule"]["min"] == {"type": "min"}
    assert old["rule"]["max"] == {"type": "max"}
    assert "gradient" not in old["rule"]
    assert "axis_position" not in old["rule"]


def test_bound_refusals_are_plain():
    from backend.spreadsheet import conditional_rule_from_spec
    cases = [
        ({**SCALE_SPEC, "lowValue": ""}, "low"),
        ({**SCALE_SPEC, "lowValue": "banana"}, "number"),
        ({**SCALE_SPEC, "highValue": "140"}, "0 to 100"),
        ({**SCALE_SPEC, "midValue": '=WEBSERVICE("https://example.com")'}, "WEBSERVICE"),
        ({**SCALE_SPEC, "midValue": "=SUM("}, "could not be read"),
        ({**SCALE_SPEC, "lowType": "banana"}, "measured"),
        ({**SCALE_SPEC, "lowType": "num", "lowValue": "80",
          "midType": "num", "midValue": "50",
          "highType": "num", "highValue": "100"}, "increasing"),
        ({**BAR_SPEC, "barMaxValue": ""}, "longest"),
        ({**BAR_SPEC, "barMinType": "percent", "barMinValue": "90",
          "barMaxType": "percent", "barMaxValue": "10"},
         "increasing"),
        ({**BAR_SPEC, "axisPosition": "sideways"}, "bars start"),
        ({**BAR_SPEC, "minLength": "120"}, "0 to 100"),
        ({**BAR_SPEC, "minLength": "90", "maxLength": "10"},
         "shortest"),
    ]
    for spec, needle in cases:
        built = conditional_rule_from_spec(spec)
        assert needle in built.get("error", ""), (spec, built)


def test_axis_semantics_when_drawing():
    from backend.spreadsheet import (
        conditional_styles,
        evaluate_workbook,
        normalize_workbook,
    )

    def bars(axis):
        rule = {"range": "A1:A5", "kind": "data_bar", "values": [],
                "colour": "#638ec6", "negative_colour": "#ff0000",
                "min": {"type": "num", "value": "-100"},
                "max": {"type": "num", "value": "100"}}
        if axis:
            rule["axis_position"] = axis
        wb = normalize_workbook(_wb([rule]))
        return conditional_styles(wb["sheets"][0],
                                  evaluate_workbook(wb)[0], wb)
    # No axis named: bars grow from the left, -50 is a quarter
    # of the -100..100 span, still in the negative colour.
    left = bars(None)
    assert left["A1"]["bar"]["fraction"] == 0.25
    assert left["A1"]["bar"]["colour"] == "#ff0000"
    assert "axis" not in left["A1"]["bar"]
    # Automatic: a middle axis because the span crosses zero.
    auto = bars("automatic")
    assert auto["A1"]["bar"]["fraction"] == -0.5
    assert auto["A1"]["bar"]["axis"] == "middle"
    assert auto["A5"]["bar"]["fraction"] == 1.0
    # Middle even when every value is positive.
    rule = {"range": "A2:A5", "kind": "data_bar", "values": [],
            "colour": "#638ec6", "axis_position": "middle",
            "min": {"type": "num", "value": "0"},
            "max": {"type": "num", "value": "100"}}
    wb = normalize_workbook(_wb([rule]))
    styles = conditional_styles(wb["sheets"][0],
                                evaluate_workbook(wb)[0], wb)
    assert styles["A4"]["bar"]["fraction"] == 0.5
    assert styles["A4"]["bar"]["axis"] == "middle"


def _authored_rules():
    from backend.spreadsheet import conditional_rule_from_spec
    return [conditional_rule_from_spec(SCALE_SPEC)["rule"],
            conditional_rule_from_spec(BAR_SPEC)["rule"]]


def test_xlsx_round_trip_bounds_negative_axis_fading():
    from backend.spreadsheet import (
        export_notes,
        export_xlsx,
        import_xlsx,
        normalize_workbook,
    )
    wb = normalize_workbook(_wb(_authored_rules()))
    data = export_xlsx(wb)
    # The negative colour and axis ride Excel's x14 extension
    # now, so the export note no longer names them as missing.
    assert not any("negative" in note
                   for note in export_notes(wb, "xlsx"))
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        sheet_xml = archive.read(
            "xl/worksheets/sheet1.xml").decode("utf-8")
    assert "x14:dataBar" in sheet_xml
    assert 'axisPosition="middle"' in sheet_xml
    assert 'gradient="1"' in sheet_xml
    back = import_xlsx(data)["sheets"][0]["conditional"]
    assert back == wb["sheets"][0]["conditional"], back


def test_ods_round_trip_bounds_and_axis_fading_named():
    from backend.spreadsheet import (
        export_ods,
        import_ods,
        normalize_workbook,
    )
    wb = normalize_workbook(_wb(_authored_rules()))
    data, note = export_ods(wb)
    # ODS carries bounds, negative colour and axis, but has no
    # fading-bar spelling — the note names exactly that.
    assert "fading" in note, note
    back = import_ods(data)["sheets"][0]["conditional"]
    scale, bar = back
    assert scale == wb["sheets"][0]["conditional"][0]
    expected = {k: v for k, v in
                wb["sheets"][0]["conditional"][1].items()
                if k != "gradient"}
    assert bar == expected, bar
    # Without fading there is nothing to name.
    solid = normalize_workbook(_wb([
        {**_authored_rules()[1]}]))
    solid["sheets"][0]["conditional"][0].pop("gradient")
    _data, note = export_ods(solid)
    assert "fading" not in note, note


def test_imported_x14_data_bar_detail_is_read():
    # The exact shape LibreOffice writes: a standard dataBar
    # rule whose extLst id points at an x14 dataBar carrying
    # the negative colour, axis and gradient. Built by hand so
    # the reader is proven, not just our writer's echo.
    from backend.spreadsheet import import_xlsx
    from openpyxl import Workbook
    from openpyxl.formatting.rule import DataBarRule
    book = Workbook()
    ws = book.active
    ws.title = "Data"
    for row, value in enumerate([-50, 0, 100], 1):
        ws[f"A{row}"] = value
    ws.conditional_formatting.add("A1:A3", DataBarRule(
        start_type="num", start_value=-100, end_type="num",
        end_value=100, color="638EC6"))
    buf = io.BytesIO()
    book.save(buf)
    with zipfile.ZipFile(io.BytesIO(buf.getvalue())) as archive:
        parts = {name: archive.read(name)
                 for name in archive.namelist()}
    xml = parts["xl/worksheets/sheet1.xml"].decode("utf-8")
    guid = "{A1D33CCE-DEF1-4061-896C-AE1F701782BE}"
    xml = xml.replace(
        "</dataBar></cfRule>",
        "</dataBar><extLst><ext "
        'xmlns:x14="http://schemas.microsoft.com/office/'
        'spreadsheetml/2009/9/main" '
        'uri="{B025F937-C7B1-47D3-B67F-A62EFF666E3E}">'
        f"<x14:id>{guid}</x14:id></ext></extLst></cfRule>", 1)
    ext = ('<extLst><ext xmlns:x14="http://schemas.microsoft'
           '.com/office/spreadsheetml/2009/9/main" '
           'uri="{78C0D931-6437-407d-A8EE-F0AAD7539E65}">'
           "<x14:conditionalFormattings>"
           '<x14:conditionalFormatting '
           'xmlns:xm="http://schemas.microsoft.com/office/'
           'excel/2006/main">'
           f'<x14:cfRule type="dataBar" id="{guid}">'
           '<x14:dataBar minLength="5" maxLength="95" '
           'axisPosition="middle" gradient="true">'
           '<x14:cfvo type="num"><xm:f>-100</xm:f></x14:cfvo>'
           '<x14:cfvo type="num"><xm:f>100</xm:f></x14:cfvo>'
           '<x14:negativeFillColor rgb="FFFF0000"/>'
           '<x14:axisColor rgb="FF123456"/>'
           "</x14:dataBar></x14:cfRule>"
           "<xm:sqref>A1:A3</xm:sqref>"
           "</x14:conditionalFormatting>"
           "</x14:conditionalFormattings></ext></extLst>")
    xml = xml.replace("</worksheet>", ext + "</worksheet>", 1)
    parts["xl/worksheets/sheet1.xml"] = xml.encode("utf-8")
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as target:
        for name, payload in parts.items():
            target.writestr(name, payload)
    rule = import_xlsx(out.getvalue())["sheets"][0]["conditional"][0]
    assert rule["kind"] == "data_bar"
    assert rule["negative_colour"] == "#ff0000"
    assert rule["axis_position"] == "middle"
    assert rule["axis_colour"] == "#123456"
    assert rule["gradient"] is True

def test_js_mirror_agrees_and_imported_rules_edit():
    script = """
import { buildConditionalRule, conditionalRuleSpec,
  conditionalStyles, conditionalDescription, normalizeWorkbook,
  evaluateWorkbook }
  from './mainfiles/frontend/js/features/create/spreadsheet_core.js';
const scale = buildConditionalRule(JSON.parse(process.argv[1]));
const bar = buildConditionalRule(JSON.parse(process.argv[2]));
const bad = buildConditionalRule({...JSON.parse(process.argv[1]),
  highValue: '140'});
const wb = normalizeWorkbook({sangam_sheet: 1, active: 0, sheets: [{
  name: 'Data',
  cells: {A1: {v: '-50'}, A2: {v: '0'}, A3: {v: '25'},
    A4: {v: '50'}, A5: {v: '100'}, D1: {v: '0'}, D2: {v: '100'}},
  conditional: [scale.rule, bar.rule]}]});
const styles = conditionalStyles(wb.sheets[0],
  evaluateWorkbook(wb)[0], wb);
// An imported custom-bound rule edits in the form and rebuilds
// to itself — nothing flattened.
const imported = {range: 'A1:A5', kind: 'colour_scale', values: [],
  stops: [{type: 'percent', value: '10', colour: '#f8696b'},
    {type: 'num', value: '40', colour: '#ffeb84'},
    {type: 'formula', value: '$D$2', colour: '#63be7b'}]};
const importedBar = {range: 'A1:A5', kind: 'data_bar', values: [],
  colour: '#638ec6', negative_colour: '#ff0000',
  min: {type: 'percentile', value: '5'},
  max: {type: 'num', value: '90'}, axis_position: 'automatic',
  axis_colour: '#123456', gradient: true, min_length: 5,
  max_length: 95, show_value: false};
const scaleSpec = conditionalRuleSpec(imported);
const barSpec = conditionalRuleSpec(importedBar);
const unknown = conditionalRuleSpec({range: 'A1:A5',
  kind: 'colour_scale', values: [], stops: [
    {type: 'formula', value: 'WEBSERVICE("https://example.com")', colour: '#f8696b'},
    {type: 'max', colour: '#63be7b'}]});
console.log(JSON.stringify({
  scale: scale.rule, bar: bar.rule, bad: bad.error,
  a2: styles.A2.fill, a4: styles.A4.fill, a5: styles.A5.fill,
  negBar: styles.A1.bar, posBar: styles.A5.bar,
  scaleWords: conditionalDescription(scale.rule),
  scaleSpec, barSpec,
  scaleRebuilt: buildConditionalRule(scaleSpec).rule,
  barRebuilt: buildConditionalRule(barSpec).rule,
  unknown}));
"""
    out = subprocess.run(
        ["node", "--input-type=module", "-e", script,
         json.dumps(SCALE_SPEC), json.dumps(BAR_SPEC)],
        cwd=_ROOT, check=False, capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    got = json.loads(out.stdout)
    from backend.spreadsheet import conditional_rule_from_spec
    assert got["scale"] == conditional_rule_from_spec(
        SCALE_SPEC)["rule"]
    assert got["bar"] == conditional_rule_from_spec(BAR_SPEC)["rule"]
    assert "0 to 100" in got["bad"]
    assert got["a2"] == "#f8696b" and got["a4"] == "#ffeb84"
    assert got["a5"] == "#63be7b"
    assert got["negBar"]["fraction"] == -1
    assert got["negBar"]["axis"] == "middle"
    assert got["negBar"]["gradient"] is True
    assert got["posBar"]["fraction"] == 1
    assert "colour scale" in got["scaleWords"]
    assert got["scaleSpec"]["lowType"] == "percent"
    assert got["scaleSpec"]["midValue"] == "40"
    assert got["scaleSpec"]["highValue"] == "=$D$2"
    assert got["scaleRebuilt"]["stops"] == [
        {"type": "percent", "value": "10", "colour": "#f8696b"},
        {"type": "num", "value": "40", "colour": "#ffeb84"},
        {"type": "formula", "value": "$D$2", "colour": "#63be7b"}]
    assert got["barSpec"]["axisPosition"] == "automatic"
    assert got["barSpec"]["gradient"] is True
    rebuilt = got["barRebuilt"]
    assert rebuilt["min"] == {"type": "percentile", "value": "5"}
    assert rebuilt["axis_position"] == "automatic"
    assert rebuilt["axis_colour"] == "#123456"
    assert rebuilt["gradient"] is True
    assert rebuilt["min_length"] == 5
    assert rebuilt["show_value"] is False
    # A formula bound Sangam cannot read stays uneditable,
    # never flattened into a guess.
    assert got["unknown"] is None


def test_grid_form_offers_bounds_in_plain_words():
    ui = (_ROOT / "mainfiles/frontend/js/features/create/"
          "spreadsheet.js").read_text(encoding="utf-8")
    for needle in ("sheet-rule-low-type", "sheet-rule-mid-type",
                   "sheet-rule-high-type", "sheet-rule-bar-min-type",
                   "sheet-rule-bar-max-type", "sheet-rule-axis",
                   "sheet-rule-gradient", "lowest value",
                   "highest value", "percent of the span",
                   "percentile", "a formula",
                   "middle line", "Fading (gradient)",
                   "lowType", "barMinType", "axisPosition"):
        assert needle in ui, needle
    # No new CSS file/class family: the panel reuses the
    # toolbar/input classes like every earlier batch.
    assert "sheet-rule-bounds" not in ui
