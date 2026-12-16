"""P27-OFFICE: formula + icon-set highlight rules and checking
(data-validation) rules can be authored in the grid, and indexed
XLSX colours import with their colour.

Closes the Phase 26 leftovers. Formula rules are written for the
range's first cell and move with each checked cell (Excel's own
convention); icon thresholds are plain percent/number/percentile
splits; checking rules cover every kind Excel/ODS carry, including
"cannot be left empty" (allow_blank=false), which now also blocks
clearing a cell. Indexed colours resolve against the file's own
palette when it carries one, else the standard Office palette,
with tint — the same rule theme colours got in P26.
"""
from __future__ import annotations

import io
import json
import os
import re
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
        cells.update({f"D{i}": {"v": t} for i, t in enumerate(
            ["Yes", "No", "Maybe"], 1)})
    return {"sangam_sheet": 1, "active": 0,
            "sheets": [{"name": "Marks", "cells": cells, **sheet}]}


# ------------------------------------------------------ formula rules
def test_formula_rule_builder_and_live_styles():
    from backend.spreadsheet import (
        conditional_description,
        conditional_rule_from_spec,
        conditional_styles,
        evaluate_workbook,
        normalize_workbook,
    )
    banded = conditional_rule_from_spec({
        "range": "A1:B5", "kind": "formula",
        "value": "=MOD(ROW(),2)=0", "fill": "#ddebf7"})
    assert "error" not in banded, banded
    # Stored without "=", as imported rules are.
    assert banded["rule"]["values"] == ["MOD(ROW(),2)=0"]
    # Written for the first cell; the $B reference moves down rows.
    paid = conditional_rule_from_spec({
        "range": "A1:A5", "kind": "formula",
        "value": '$B1="Paid"', "fill": "#c6efce", "bold": True})
    assert "error" not in paid, paid
    wb = normalize_workbook(_wb(conditional=[
        paid["rule"], banded["rule"]]))
    styles = conditional_styles(wb["sheets"][0],
                                evaluate_workbook(wb)[0])
    assert styles["A1"]["fill"] == "#c6efce"   # B1 Paid
    assert styles["A4"]["fill"] == "#c6efce"   # B4 Paid, first wins
    assert styles["A2"]["fill"] == "#ddebf7"   # even row band
    assert "A3" not in styles                  # Pending, odd row
    assert "MOD(ROW(),2)=0" in conditional_description(
        banded["rule"])


def test_formula_rule_refuses_plainly():
    from backend.spreadsheet import conditional_rule_from_spec
    cases = [
        ({"range": "A1:A5", "kind": "formula", "value": "  ",
          "fill": "#ffc7ce"}, "formula"),
        ({"range": "A1:A5", "kind": "formula", "value": "=A1>",
          "fill": "#ffc7ce"}, "could not be read"),
        ({"range": "A1:A5", "kind": "formula",
          "value": '=WEBSERVICE("https://example.com")', "fill": "#ffc7ce"},
         "WEBSERVICE"),
        ({"range": "A1:A5", "kind": "formula",
          "value": "=" + "A1+" * 200 + "1",
          "fill": "#ffc7ce"}, "too long"),
        ({"range": "A1:A5", "kind": "formula", "value": "=A1>1"},
         "colour"),
    ]
    for spec, needle in cases:
        built = conditional_rule_from_spec(spec)
        assert needle in built.get("error", ""), (spec, built)


# --------------------------------------------------------- icon rules
def test_icon_rule_builder_and_live_styles():
    from backend.spreadsheet import (
        conditional_description,
        conditional_rule_from_spec,
        conditional_styles,
        evaluate_workbook,
        normalize_workbook,
    )
    built = conditional_rule_from_spec({
        "range": "A1:A5", "kind": "icon_set",
        "iconSet": "3TrafficLights1", "thresholdType": "percent",
        "thresholds": "0, 50, 80"})
    assert "error" not in built, built
    rule = built["rule"]
    assert rule["icon_set"] == "3TrafficLights1"
    assert rule["thresholds"] == [
        {"type": "percent", "value": "0"},
        {"type": "percent", "value": "50"},
        {"type": "percent", "value": "80"}]
    numbers = conditional_rule_from_spec({
        "range": "A1:A5", "kind": "icon_set", "iconSet": "4Rating",
        "thresholdType": "num", "thresholds": [0, 40, 80, 100],
        "reverse": True, "showValue": False})["rule"]
    assert numbers["reverse"] is True
    assert numbers["show_value"] is False
    wb = normalize_workbook(_wb(conditional=[rule]))
    styles = conditional_styles(wb["sheets"][0],
                                evaluate_workbook(wb)[0])
    # Span 5..120: 50% = 62.5, 80% = 97.
    assert styles["A1"]["icon"]["index"] == 0    # 5
    assert styles["A3"]["icon"]["index"] == 1    # 95
    assert styles["A5"]["icon"]["index"] == 2    # 120
    assert "traffic" in conditional_description(rule).lower()


def test_icon_rule_refuses_plainly():
    from backend.spreadsheet import conditional_rule_from_spec
    cases = [
        ({"range": "A1:A5", "kind": "icon_set",
          "iconSet": "9Stars", "thresholdType": "percent",
          "thresholds": "0, 50, 80"}, "icon"),
        ({"range": "A1:A5", "kind": "icon_set",
          "iconSet": "3Arrows", "thresholdType": "percent",
          "thresholds": "0, 50"}, "3"),
        ({"range": "A1:A5", "kind": "icon_set",
          "iconSet": "3Arrows", "thresholdType": "percent",
          "thresholds": "0, 80, 50"}, "increasing"),
        ({"range": "A1:A5", "kind": "icon_set",
          "iconSet": "3Arrows", "thresholdType": "percent",
          "thresholds": "0, 50, 120"}, "100"),
        ({"range": "A1:A5", "kind": "icon_set",
          "iconSet": "3Arrows", "thresholdType": "formula",
          "thresholds": '=0; =WEBSERVICE("https://example.com"); =80'},
         "WEBSERVICE"),
        ({"range": "A1:A5", "kind": "icon_set",
          "iconSet": "3Arrows", "thresholdType": "num",
          "thresholds": "0, x, 80"}, "number"),
    ]
    for spec, needle in cases:
        built = conditional_rule_from_spec(spec)
        assert needle in built.get("error", ""), (spec, built)


# ----------------------------------------------------- checking rules
def _validation_specs():
    return [
        {"range": "C1:C5", "kind": "list",
         "choices": "Yes\nNo\nMaybe", "allowBlank": False,
         "promptTitle": "Answer", "prompt": "Pick one",
         "errorTitle": "Not a choice", "error": "Use Yes, No or Maybe"},
        {"range": "C1:C5", "kind": "list", "sourceRange": "D1:D3"},
        {"range": "A1:A5", "kind": "whole", "operator": "between",
         "value": "0", "value2": "100"},
        {"range": "A1:A5", "kind": "decimal",
         "operator": "greater_than", "value": "0"},
        {"range": "A1:A5", "kind": "whole", "value": ""},
        {"range": "A1:A5", "kind": "date", "operator": "between",
         "value": "2026-01-01", "value2": "2026-12-31"},
        {"range": "A1:A5", "kind": "time",
         "operator": "greater_than_or_equal", "value": "9:00"},
        {"range": "B1:B5", "kind": "text_length",
         "operator": "less_than_or_equal", "value": "10"},
        {"range": "A1:A5", "kind": "custom", "value": "=A1>$B$1"},
    ]


def test_validation_builder_makes_every_kind():
    from backend.spreadsheet import (
        normalize_workbook,
        validation_rule_from_spec,
    )
    rules = []
    for spec in _validation_specs():
        built = validation_rule_from_spec(spec)
        assert "error" not in built, (spec, built)
        rules.append(built["rule"])
    sheet = normalize_workbook(_wb(validations=rules))["sheets"][0]
    got = sheet["validations"]
    assert [r["kind"] for r in got] == [
        s["kind"] for s in _validation_specs()]
    assert got[0]["values"] == ["Yes", "No", "Maybe"]
    assert got[0]["allow_blank"] is False
    assert got[0]["prompt"] == "Pick one"
    assert got[0]["error"] == "Use Yes, No or Maybe"
    assert got[1]["values"] == ["D1:D3"] and got[1]["source"] == "range"
    assert got[4]["values"] == []          # any whole number
    assert "operator" not in got[4]
    assert got[6]["values"] == ["09:00"]   # zero-padded
    assert got[8]["values"] == ["A1>$B$1"]


def test_validation_builder_refuses_plainly():
    from backend.spreadsheet import validation_rule_from_spec
    cases = [
        ({"range": "nope", "kind": "whole", "value": "1"}, "range"),
        ({"range": "A1:Z5000", "kind": "whole", "value": "1"},
         "10,000"),
        ({"range": "A1:A5", "kind": "list", "choices": " \n "},
         "choice"),
        # P28-OFFICE: Other!D1:D3 is accepted now; a source
        # that is not cells at all still refuses plainly.
        ({"range": "A1:A5", "kind": "list",
          "sourceRange": "Other!banana"}, "another sheet"),
        ({"range": "A1:A5", "kind": "whole", "operator": "between",
          "value": "100", "value2": "0"}, "smaller"),
        ({"range": "A1:A5", "kind": "whole",
          "operator": "greater_than", "value": "1.5"}, "whole"),
        ({"range": "A1:A5", "kind": "decimal",
          "operator": "greater_than", "value": "abc"}, "number"),
        ({"range": "A1:A5", "kind": "date",
          "operator": "greater_than", "value": "2026-02-31"}, "date"),
        ({"range": "A1:A5", "kind": "time",
          "operator": "greater_than", "value": "25:00"}, "time"),
        ({"range": "A1:A5", "kind": "text_length",
          "operator": "less_than", "value": "-1"}, "length"),
        ({"range": "A1:A5", "kind": "custom", "value": "=A1>"},
         "could not be read"),
        ({"range": "A1:A5", "kind": "bogus"}, "kind"),
    ]
    for spec, needle in cases:
        built = validation_rule_from_spec(spec)
        assert needle in built.get("error", ""), (spec, built)


def test_validation_enforcement_including_cannot_be_empty():
    from backend.spreadsheet import (
        normalize_workbook,
        validation_check,
        validation_rule_from_spec,
    )
    rules = [validation_rule_from_spec(s)["rule"]
             for s in _validation_specs()[:3]]
    sheet = normalize_workbook(_wb(validations=rules))["sheets"][0]
    # First matching rule wins per cell (the list on C, whole on A).
    assert validation_check(sheet, "C1", "Yes") is None
    assert "one of" in validation_check(sheet, "C1", "Perhaps")
    # allow_blank=false: clearing is blocked, plainly.
    empty = validation_check(sheet, "C1", "")
    assert "cannot be left empty" in empty, empty
    assert validation_check(sheet, "A1", "50") is None
    assert "whole number" in validation_check(sheet, "A1", "101")
    # A rule that allows empty (or never said) still lets it clear.
    sheet2 = normalize_workbook(_wb(validations=[
        {"range": "A1:A5", "kind": "whole", "operator": "between",
         "values": ["0", "100"]}]))["sheets"][0]
    assert validation_check(sheet2, "A1", "") is None


def test_validation_create_edit_delete_and_cap():
    import pytest
    from backend.spreadsheet import (
        SpreadsheetError,
        delete_validation_rule,
        normalize_workbook,
        upsert_validation_rule,
        validation_rule_from_spec,
    )
    wb = normalize_workbook(_wb())
    first = validation_rule_from_spec(_validation_specs()[2])["rule"]
    wb = upsert_validation_rule(wb, 0, first)
    second = validation_rule_from_spec(_validation_specs()[0])["rule"]
    wb = upsert_validation_rule(wb, 0, second)
    # New checking rules go last: an older rule on the same cells
    # keeps deciding, so adding one never silently overrides it.
    assert [r["kind"] for r in wb["sheets"][0]["validations"]] == [
        "whole", "list"]
    edited = validation_rule_from_spec({
        **_validation_specs()[2], "value2": "90"})["rule"]
    wb = upsert_validation_rule(wb, 0, edited, index=0)
    assert wb["sheets"][0]["validations"][0]["values"] == ["0", "90"]
    wb = delete_validation_rule(wb, 0, 0)
    wb = delete_validation_rule(wb, 0, 0)
    assert "validations" not in wb["sheets"][0]
    full = normalize_workbook(_wb(validations=[dict(first)] * 100))
    with pytest.raises(SpreadsheetError, match="100"):
        upsert_validation_rule(full, 0, first)


# --------------------------------------------------- indexed colours
def _indexed_xlsx(custom_palette=False) -> bytes:
    from openpyxl import Workbook
    from openpyxl.formatting.rule import (
        ColorScaleRule,
        DataBarRule,
        Rule,
    )
    from openpyxl.styles import Font, PatternFill
    from openpyxl.styles.colors import Color
    from openpyxl.styles.differential import DifferentialStyle
    book = Workbook()
    ws = book.active
    ws.title = "Marks"
    for row, value in enumerate([5, 50, 95], 1):
        for col in (1, 2, 3, 4):
            ws.cell(row=row, column=col, value=value)
    # indexed 10 = red, 12 = blue in the standard palette.
    dxf = DifferentialStyle(
        fill=PatternFill("solid", fgColor=Color(indexed=10)),
        font=Font(color=Color(indexed=12), bold=True))
    ws.conditional_formatting.add("A1:A3", Rule(
        type="cellIs", operator="greaterThan", formula=["90"],
        dxf=dxf))
    ws.conditional_formatting.add("B1:B3", ColorScaleRule(
        start_type="min", start_color=Color(indexed=10),
        end_type="max", end_color=Color(indexed=11)))
    ws.conditional_formatting.add("C1:C3", DataBarRule(
        start_type="min", end_type="max",
        color=Color(indexed=12)))
    # Tinted indexed (red lighter 40% = #ff6666) + system colours
    # 64 (foreground, black) and 65 (background, white).
    dxf2 = DifferentialStyle(
        fill=PatternFill("solid",
                         fgColor=Color(indexed=10, tint=0.4)),
        font=Font(color=Color(indexed=64)))
    ws.conditional_formatting.add("D1:D3", Rule(
        type="cellIs", operator="lessThan", formula=["10"],
        dxf=dxf2))
    buf = io.BytesIO()
    book.save(buf)
    data = buf.getvalue()
    if not custom_palette:
        return data
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        parts = {n: archive.read(n) for n in archive.namelist()}
    styles = parts["xl/styles.xml"].decode("utf-8")
    match = re.search(r"<indexedColors>(.*?)</indexedColors>",
                      styles)
    entries = re.findall(r'<rgbColor rgb="([0-9A-Fa-f]+)"/>',
                         match.group(1))
    assert len(entries) == 64
    entries[10] = "00123456"  # the file recolours palette slot 10
    palette = ("<indexedColors>" + "".join(
        f'<rgbColor rgb="{entry}"/>' for entry in entries)
        + "</indexedColors>")
    parts["xl/styles.xml"] = (
        styles[:match.start()] + palette
        + styles[match.end():]).encode("utf-8")
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, blob in parts.items():
            archive.writestr(name, blob)
    return out.getvalue()


def test_indexed_colours_import_with_colour():
    from backend.spreadsheet import import_xlsx
    sheet = import_xlsx(_indexed_xlsx())["sheets"][0]
    by_range = {r["range"]: r for r in sheet["conditional"]}
    assert by_range["A1:A3"]["fill"] == "#ff0000"
    assert by_range["A1:A3"]["font"] == "#0000ff"
    # The colour scale used to drop entirely (stops had no colour).
    scale = by_range["B1:B3"]
    assert [s["colour"] for s in scale["stops"]] == [
        "#ff0000", "#00ff00"]
    assert by_range["C1:C3"]["colour"] == "#0000ff"
    assert by_range["D1:D3"]["fill"] == "#ff6666"   # tint applied
    assert by_range["D1:D3"]["font"] == "#000000"   # indexed 64


def test_custom_indexed_palette_in_file_wins():
    from backend.spreadsheet import import_xlsx
    sheet = import_xlsx(
        _indexed_xlsx(custom_palette=True))["sheets"][0]
    by_range = {r["range"]: r for r in sheet["conditional"]}
    assert by_range["A1:A3"]["fill"] == "#123456"
    assert by_range["B1:B3"]["stops"][0]["colour"] == "#123456"


# --------------------------------------------------------- round-trip
def test_authored_rules_round_trip_xlsx_and_ods():
    from backend.spreadsheet import (
        conditional_rule_from_spec,
        export_ods,
        export_xlsx,
        import_ods,
        import_xlsx,
        normalize_workbook,
        validation_rule_from_spec,
    )
    conditional = [
        conditional_rule_from_spec({
            "range": "A1:B5", "kind": "formula",
            "value": "=MOD(ROW(),2)=0", "fill": "#ddebf7"})["rule"],
        conditional_rule_from_spec({
            "range": "A1:A5", "kind": "icon_set",
            "iconSet": "3TrafficLights1",
            "thresholdType": "percent",
            "thresholds": "0, 50, 80"})["rule"],
    ]
    # Distinct ranges: an ODS cell can name only one checking
    # rule, so overlapping rules are the note case below.
    ranges = ["C1:C5", "E1:E3", "A1:A5", "F1:F5", "G1:G5",
              "H1:H5", "I1:I5", "B1:B5", "J1:J5"]
    specs = [{**spec, "range": rng} for spec, rng in
             zip(_validation_specs(), ranges, strict=True)]
    specs[8] = {**specs[8], "value": "=J1>$B$1"}
    validations = [validation_rule_from_spec(s)["rule"]
                   for s in specs]
    wb = normalize_workbook(_wb(conditional=conditional,
                                validations=validations))
    for back in (import_xlsx(export_xlsx(wb)),
                 import_ods(export_ods(wb, "Marks")[0])):
        sheet = back["sheets"][0]
        cond = {r["kind"]: r for r in sheet["conditional"]}
        assert cond["formula"]["values"] == ["MOD(ROW(),2)=0"]
        assert cond["formula"]["fill"] == "#ddebf7"
        assert cond["icon_set"]["icon_set"] == "3TrafficLights1"
        assert [t["value"] for t in
                cond["icon_set"]["thresholds"]] == ["0", "50", "80"]
        # By range: ODS import orders rules by cell position.
        vals = {r["range"]: r for r in sheet["validations"]}
        assert [vals[rng]["kind"] for rng in ranges] == [
            s["kind"] for s in _validation_specs()]
        assert vals["C1:C5"]["values"] == ["Yes", "No", "Maybe"]
        assert vals["C1:C5"]["allow_blank"] is False
        assert vals["C1:C5"]["prompt"] == "Pick one"
        assert vals["C1:C5"]["error"] == "Use Yes, No or Maybe"
        assert vals["E1:E3"]["source"] == "range"
        assert vals["G1:G5"]["values"] == []  # any whole number
        assert vals["J1:J5"]["values"] == ["J1>$B$1"]


def test_ods_overlapping_checking_rules_are_named_not_dropped():
    """An ODS cell names one checking rule; when rules overlap
    the last covering rule is carried and the note says so.
    Excel carries every rule."""
    from backend.spreadsheet import (
        export_ods,
        export_xlsx,
        import_ods,
        import_xlsx,
        normalize_workbook,
        validation_rule_from_spec,
    )
    rules = [validation_rule_from_spec(s)["rule"]
             for s in _validation_specs()[:3]]
    wb = normalize_workbook(_wb(validations=rules))
    data, note = export_ods(wb, "Marks")
    assert "overlap" in note and "Excel" in note, note
    ods_kinds = [r["kind"] for r in
                 import_ods(data)["sheets"][0]["validations"]]
    assert sorted(ods_kinds) == ["list", "whole"]  # last wins
    xlsx_kinds = [r["kind"] for r in
                  import_xlsx(export_xlsx(wb))["sheets"][0]
                  ["validations"]]
    assert xlsx_kinds == ["list", "list", "whole"]


def test_newer_icon_set_exports_honestly_not_a_crash():
    """3Stars is a newer Excel set: since P28-OFFICE it travels
    in XLSX as Excel's x14 extension and in ODS as calcext, and
    no export note claims it missing."""
    from backend.spreadsheet import (
        export_notes,
        export_ods,
        export_xlsx,
        import_ods,
        import_xlsx,
        normalize_workbook,
    )
    wb = normalize_workbook(_wb(conditional=[{
        "range": "A1:A5", "kind": "icon_set", "values": [],
        "icon_set": "3Stars",
        "thresholds": [{"type": "percent", "value": v}
                       for v in ("0", "50", "80")]}]))
    back = import_xlsx(export_xlsx(wb))["sheets"][0]
    assert back["conditional"][0]["icon_set"] == "3Stars"
    assert not any("icon" in note
                   for note in export_notes(wb, "xlsx"))
    ods_back = import_ods(export_ods(wb, "Marks")[0])["sheets"][0]
    assert ods_back["conditional"][0]["icon_set"] == "3Stars"


# ------------------------------------------------- formula functions
def test_row_column_and_predicate_functions_both_places():
    from backend.spreadsheet import evaluate_workbook, normalize_workbook
    cells = {
        "A1": {"v": "5"}, "A2": {"v": "=ROW()"},
        "A3": {"v": "=COLUMN(B3)"}, "A4": {"v": "=ISBLANK(B4)"},
        "A5": {"v": "=ISNUMBER(A1)"}, "B5": {"v": "=ISTEXT(A1)"},
        "A6": {"v": '=SEARCH("paid","Paid late")'},
        "A7": {"v": '=ISERROR(FIND("x","abc"))'},
    }
    wb = normalize_workbook(_wb(cells))
    values = evaluate_workbook(wb)[0]
    assert values["A2"] == 2
    assert values["A3"] == 2
    assert values["A4"] is True
    assert values["A5"] is True
    assert values["B5"] is False
    assert values["A6"] == 1
    assert values["A7"] is True


# ------------------------------------------------------------ JS twin
def test_js_mirror_builds_edits_and_checks_the_same():
    script = """
import { buildConditionalRule, conditionalRuleSpec,
  buildValidationRule, validationRuleSpec, upsertValidationRule,
  deleteValidationRule, validationCheck, normalizeWorkbook,
  evaluateWorkbook, conditionalStyles }
  from './mainfiles/frontend/js/features/create/spreadsheet_core.js';
const formula = buildConditionalRule({range: 'A1:B5',
  kind: 'formula', value: '=MOD(ROW(),2)=0', fill: '#ddebf7'});
const badFormula = buildConditionalRule({range: 'A1:A5',
  kind: 'formula', value: '=WEBSERVICE("https://example.com")',
  fill: '#ffc7ce'});
const icons = buildConditionalRule({range: 'A1:A5',
  kind: 'icon_set', iconSet: '3TrafficLights1',
  thresholdType: 'percent', thresholds: '0, 50, 80'});
const specs = JSON.parse(process.argv[1]);
const built = specs.map((s) => buildValidationRule(s));
let wb = normalizeWorkbook(JSON.parse(process.argv[2]));
wb.sheets[0].conditional = [formula.rule, icons.rule];
wb = normalizeWorkbook(wb);
const styles = conditionalStyles(wb.sheets[0],
  evaluateWorkbook(wb)[0]);
wb = upsertValidationRule(wb, 0, built[2].rule);
wb = upsertValidationRule(wb, 0, built[0].rule);
const sheet = wb.sheets[0];
const empty = validationCheck(sheet, 'C1', '');
const formulaSpec = conditionalRuleSpec(formula.rule);
const iconSpec = conditionalRuleSpec(icons.rule);
const detailedIcons = conditionalRuleSpec({range: 'A1:A5',
  kind: 'icon_set', values: [], icon_set: '3TrafficLights1',
  thresholds: [{type: 'formula', value: 'A1'},
    {type: 'percent', value: '50'},
    {type: 'percent', value: '80'}]});
const listSpec = validationRuleSpec(built[0].rule);
const rangeSpec = validationRuleSpec(built[1].rule);
const crossSheet = validationRuleSpec({range: 'C1:C5',
  kind: 'list', values: ['Other!$D$1:$D$3'], source: 'range'});
const exprBound = validationRuleSpec({range: 'A1:A5',
  kind: 'whole', operator: 'greater_than', values: ['$B$1']});
wb = deleteValidationRule(wb, 0, 0);
console.log(JSON.stringify({
  formulaValues: formula.rule?.values, badFormula: badFormula.error,
  iconSet: icons.rule?.icon_set,
  thresholds: icons.rule?.thresholds,
  kinds: built.map((b) => b.rule?.kind || b.error),
  choices: built[0].rule?.values,
  allowBlank: built[0].rule?.allow_blank,
  anyWhole: built[4].rule,
  time: built[6].rule?.values,
  a2: styles.A2?.fill || null,
  a5icon: styles.A5?.icon?.index,
  empty, formulaSpec, iconSpec, detailedIcons,
  listSpec, rangeSpec, crossSheet, exprBound,
  left: wb.sheets[0].validations.map((r) => r.kind),
}));
"""
    out = subprocess.run(
        ["node", "--input-type=module", "-e", script,
         json.dumps(_validation_specs()), json.dumps(_wb())],
        check=False, cwd=_ROOT, capture_output=True, text=True,
        timeout=60)
    assert out.returncode == 0, out.stderr
    got = json.loads(out.stdout.strip().splitlines()[-1])
    assert got["formulaValues"] == ["MOD(ROW(),2)=0"]
    assert "WEBSERVICE" in got["badFormula"]
    assert got["iconSet"] == "3TrafficLights1"
    assert [t["value"] for t in got["thresholds"]] == ["0", "50", "80"]
    assert got["kinds"] == [s["kind"] for s in _validation_specs()]
    assert got["choices"] == ["Yes", "No", "Maybe"]
    assert got["allowBlank"] is False
    assert got["anyWhole"]["values"] == []
    assert got["time"] == ["09:00"]
    assert got["a2"] == "#ddebf7"
    assert got["a5icon"] == 2
    assert "cannot be left empty" in got["empty"]
    assert got["formulaSpec"]["value"] == "=MOD(ROW(),2)=0"
    assert got["iconSpec"]["iconSet"] == "3TrafficLights1"
    assert got["iconSpec"]["thresholds"] == "0, 50, 80"
    assert got["detailedIcons"] is None
    assert got["listSpec"]["choices"] == "Yes\nNo\nMaybe"
    assert got["listSpec"]["allowBlank"] is False
    assert got["rangeSpec"]["sourceRange"] == "D1:D3"
    # P28-OFFICE: cross-sheet choices and expression bounds are
    # editable in the form now.
    assert got["crossSheet"]["sourceRange"] == "Other!$D$1:$D$3"
    assert got["exprBound"]["value"] == "=$B$1"
    assert got["left"] == ["list"]


def test_grid_ui_offers_formula_icon_and_checking_authoring():
    ui = (_ROOT / "mainfiles/frontend/js/features/create"
          / "spreadsheet.js").read_text(encoding="utf-8")
    for needle in ("Checking rules", "Formula is true",
                   "Traffic lights", "Choose from a list",
                   "Whole number", "Text length",
                   "cannot be left empty",
                   "buildValidationRule", "data-valid-edit",
                   "data-valid-delete", "first cell"):
        assert needle in ui, needle
    css = (_ROOT / "mainfiles/frontend/css/style.css").read_text(
        encoding="utf-8")
    assert "sheet-valid" not in css.replace("sheet-valid-list", "")
    assert "sheet-rules" not in css
