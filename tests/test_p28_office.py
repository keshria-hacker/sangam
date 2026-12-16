"""P28-OFFICE: cross-sheet choice sources, expression bounds and
newer icon sets are authorable and round-trip; stop-if-true and
warn-but-allow checking rules survive.

Closes the Phase 27 leftovers. Choices can come from cells on
another sheet (the old code stripped the sheet name and read the
wrong sheet); a bound typed with a leading "=" is an expression
(=$B$1, =TODAY()) in checking rules, cell-is highlight rules and
icon thresholds; 3Stars/3Triangles/5Boxes author in the grid and
travel in XLSX as Excel's x14 extension (the spelling LibreOffice
writes, which Sangam previously dropped on import). Sibling gaps
found by probing: stopIfTrue and warning/information error styles
were dropped on import, and ODS bounds written by LibreOffice
([.$B$1], DATE(2026;1;31)) imported untranslated.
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


def _book():
    return {"sangam_sheet": 1, "active": 0, "sheets": [
        {"name": "Entry", "cells": {
            "A1": {"v": "Red"}, "B1": {"v": "10"}, "B2": {"v": "4"},
            "C1": {"v": "50"}, "C2": {"v": "95"}, "C3": {"v": "5"}}},
        {"name": "My Lists", "cells": {
            "A1": {"v": "Red"}, "A2": {"v": "Green"},
            "A3": {"v": '=CONCAT("Bl","ue")'}, "A4": {"v": "42"}}},
    ]}


# ------------------------------------------- cross-sheet choices
def test_cross_sheet_choices_author_check_and_options():
    from backend.spreadsheet import (
        normalize_workbook,
        validation_check,
        validation_rule_from_spec,
    )
    built = validation_rule_from_spec({
        "range": "A1:A5", "kind": "list",
        "sourceRange": "'My Lists'!A1:A4",
        "sheetName": "Entry",
        "sheetNames": ["Entry", "My Lists"]})
    assert "error" not in built, built
    # Canonical stored form: quoted sheet, absolute range.
    assert built["rule"]["values"] == ["'My Lists'!$A$1:$A$4"]
    assert built["rule"]["source"] == "range"
    wb = _book()
    wb["sheets"][0]["validations"] = [built["rule"]]
    wb = normalize_workbook(wb)
    sheet = wb["sheets"][0]
    # Choices read from My Lists (formula result included), never
    # from the same cells on Entry.
    assert validation_check(sheet, "A2", "Green", wb) is None
    assert validation_check(sheet, "A2", "Blue", wb) is None
    assert validation_check(sheet, "A2", "42", wb) is None
    assert "one of" in validation_check(sheet, "A2", "10", wb)
    # Without the workbook the other sheet cannot be read, so the
    # rule never blocks on a guess (and never reads Entry's cells).
    assert validation_check(sheet, "A2", "Green") is None
    assert validation_check(sheet, "A2", "10") is None


def test_cross_sheet_source_refusals_and_same_sheet_collapse():
    from backend.spreadsheet import validation_rule_from_spec
    unknown = validation_rule_from_spec({
        "range": "A1:A5", "kind": "list",
        "sourceRange": "Nope!A1:A3", "sheetName": "Entry",
        "sheetNames": ["Entry", "My Lists"]})
    assert "Nope" in unknown.get("error", ""), unknown
    bad = validation_rule_from_spec({
        "range": "A1:A5", "kind": "list",
        "sourceRange": "My Lists!banana", "sheetName": "Entry",
        "sheetNames": ["Entry", "My Lists"]})
    assert "error" in bad, bad
    same = validation_rule_from_spec({
        "range": "A1:A5", "kind": "list",
        "sourceRange": "Entry!D1:D3", "sheetName": "Entry",
        "sheetNames": ["Entry", "My Lists"]})
    assert same["rule"]["values"] == ["D1:D3"], same


def test_imported_mangled_list_source_canonicalises():
    from backend.spreadsheet import normalize_workbook
    wb = _book()
    # Shapes older Sangam ODS exports and LibreOffice produced.
    wb["sheets"][0]["validations"] = [
        {"range": "A1:A5", "kind": "list", "source": "range",
         "values": ["My Lists!$A$1:My Lists!$A$3"]},
        {"range": "B1:B5", "kind": "list", "source": "range",
         "values": ["Lists!$A$1:$A$3"]}]
    wb = normalize_workbook(wb)
    values = [r["values"] for r in wb["sheets"][0]["validations"]]
    assert values == [["'My Lists'!$A$1:$A$3"],
                      ["Lists!$A$1:$A$3"]], values


# --------------------------------------------- expression bounds
def test_expression_bounds_author_and_enforce():
    from backend.spreadsheet import (
        normalize_workbook,
        validation_check,
        validation_rule_from_spec,
    )
    specs = [
        {"range": "A1:A5", "kind": "whole",
         "operator": "less_than_or_equal", "value": "=$B$1"},
        {"range": "D1:D5", "kind": "decimal",
         "operator": "between", "value": "0",
         "value2": "=SUM($B$1:$B$2)"},
        {"range": "E1:E5", "kind": "date",
         "operator": "greater_than_or_equal", "value": "=TODAY()"},
        {"range": "F1:F5", "kind": "time",
         "operator": "less_than", "value": "=TIME(17,0,0)"},
        {"range": "G1:G5", "kind": "text_length",
         "operator": "less_than_or_equal", "value": "=$B$2"},
        # Relative bound moves with the checked cell: A2 <= B2 (4),
        # A3 <= B3 (empty -> unreadable -> never blocks).
        {"range": "H1:H5", "kind": "whole",
         "operator": "less_than_or_equal", "value": "=$B1"},
    ]
    rules = []
    for spec in specs:
        built = validation_rule_from_spec(spec)
        assert "error" not in built, (spec, built)
        rules.append(built["rule"])
    # Stored without "=", as imported rules are.
    assert rules[0]["values"] == ["$B$1"]
    assert rules[2]["values"] == ["TODAY()"]
    wb = _book()
    wb["sheets"][0]["validations"] = rules
    wb = normalize_workbook(wb)
    sheet = wb["sheets"][0]
    assert validation_check(sheet, "A2", "10", wb) is None
    assert "whole number" in validation_check(sheet, "A2", "11", wb)
    assert validation_check(sheet, "D2", "14", wb) is None
    assert validation_check(sheet, "D2", "15", wb) is not None
    assert validation_check(sheet, "E2", "2999-01-01", wb) is None
    assert validation_check(sheet, "E2", "2000-01-01", wb) is not None
    assert validation_check(sheet, "F2", "16:59", wb) is None
    assert validation_check(sheet, "F2", "17:00", wb) is not None
    assert validation_check(sheet, "G2", "abcd", wb) is None
    assert validation_check(sheet, "G2", "abcde", wb) is not None
    assert validation_check(sheet, "H2", "4", wb) is None
    assert validation_check(sheet, "H2", "5", wb) is not None
    bad = validation_rule_from_spec({
        "range": "A1:A5", "kind": "whole",
        "operator": "less_than", "value": '=WEBSERVICE("https://example.com")'})
    assert "WEBSERVICE" in bad.get("error", ""), bad


def test_unreadable_imported_bound_never_blocks():
    from backend.spreadsheet import normalize_workbook, validation_check
    wb = _book()
    wb["sheets"][0]["validations"] = [
        {"range": "A1:A5", "kind": "date",
         "operator": "greater_than_or_equal",
         "values": ['WEBSERVICE("https://example.com")']},
        {"range": "B1:B5", "kind": "whole",
         "operator": "less_than", "values": ["[.$B$1]"]}]
    wb = normalize_workbook(wb)
    sheet = wb["sheets"][0]
    # A bound Sangam cannot read never blocks a real value...
    assert validation_check(sheet, "A2", "2026-01-31", wb) is None
    assert validation_check(sheet, "B3", "5", wb) is None
    # ...but a value of the wrong type still fails plainly.
    assert validation_check(sheet, "A2", "not a date", wb) is not None


def test_cell_is_expression_bound_and_icon_formula_thresholds():
    from backend.spreadsheet import (
        conditional_rule_from_spec,
        conditional_styles,
        evaluate_workbook,
        normalize_workbook,
    )
    cell_is = conditional_rule_from_spec({
        "range": "C1:C3", "kind": "cell_is",
        "operator": "greater_than", "value": "=$B$1",
        "fill": "#ffc7ce"})
    assert "error" not in cell_is, cell_is
    assert cell_is["rule"]["values"] == ["$B$1"]
    icons = conditional_rule_from_spec({
        "range": "C1:C3", "kind": "icon_set", "iconSet": "3Stars",
        "thresholdType": "formula",
        "thresholds": "=0; =$B$1; =SUM($B$1:$B$2)*5"})
    assert "error" not in icons, icons
    assert icons["rule"]["thresholds"] == [
        {"type": "formula", "value": "0"},
        {"type": "formula", "value": "$B$1"},
        {"type": "formula", "value": "SUM($B$1:$B$2)*5"}]
    wb = _book()
    wb["sheets"][0]["conditional"] = [cell_is["rule"], icons["rule"]]
    wb = normalize_workbook(wb)
    styles = conditional_styles(wb["sheets"][0],
                                evaluate_workbook(wb)[0], wb)
    assert styles["C1"]["fill"] == "#ffc7ce"      # 50 > 10
    assert "fill" not in styles.get("C3", {})     # 5 is not
    assert styles["C3"]["icon"]["index"] == 0     # 5 < 10
    assert styles["C1"]["icon"]["index"] == 1     # 10 <= 50 < 70
    assert styles["C2"]["icon"]["index"] == 2     # 95 >= 70
    bad = conditional_rule_from_spec({
        "range": "C1:C3", "kind": "icon_set", "iconSet": "3Arrows",
        "thresholdType": "formula", "thresholds": '0; =WEBSERVICE("https://example.com"); 9'})
    assert "WEBSERVICE" in bad.get("error", ""), bad


# ------------------------------------------------- newer icon sets
def test_newer_icon_sets_author_and_xlsx_x14_round_trip():
    from backend.spreadsheet import (
        conditional_rule_from_spec,
        export_notes,
        export_ods,
        export_xlsx,
        import_ods,
        import_xlsx,
        normalize_workbook,
    )
    for name in ("3Stars", "3Triangles", "5Boxes"):
        count = int(name[0])
        thresholds = ", ".join(str(i * 20) for i in range(count))
        built = conditional_rule_from_spec({
            "range": "C1:C3", "kind": "icon_set", "iconSet": name,
            "thresholdType": "percent", "thresholds": thresholds})
        assert "error" not in built, (name, built)
    wb = _book()
    wb["sheets"][0]["conditional"] = [
        {"range": "C1:C3", "kind": "cell_is",
         "operator": "greater_than", "values": ["90"],
         "fill": "#ffc7ce"},
        {"range": "C1:C3", "kind": "icon_set", "values": [],
         "icon_set": "3Stars", "reverse": True,
         "thresholds": [{"type": "percent", "value": v}
                        for v in ("0", "33", "67")]},
        {"range": "C1:C3", "kind": "cell_is",
         "operator": "greater_than", "values": ["10"],
         "fill": "#c6efce"}]
    wb = normalize_workbook(wb)
    data = export_xlsx(wb)
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        sheet_xml = archive.read(
            "xl/worksheets/sheet1.xml").decode("utf-8")
    assert 'iconSet="3Stars"' in sheet_xml
    assert "x14:conditionalFormatting" in sheet_xml
    back = import_xlsx(data)["sheets"][0]["conditional"]
    # Priority order interleaves standard and x14 rules as authored.
    assert [r["kind"] for r in back] == [
        "cell_is", "icon_set", "cell_is"], back
    assert back[1]["icon_set"] == "3Stars"
    assert back[1]["reverse"] is True
    assert [t["value"] for t in back[1]["thresholds"]] == [
        "0", "33", "67"]
    assert not any("icon" in note
                   for note in export_notes(wb, "xlsx"))
    ods_back = import_ods(export_ods(wb, "Entry")[0])["sheets"][0]
    assert ods_back["conditional"][1]["icon_set"] == "3Stars"


# -------------------------------------- stop-if-true / warn style
def test_stop_if_true_and_warning_style_live_and_round_trip():
    from backend.spreadsheet import (
        conditional_rule_from_spec,
        conditional_styles,
        evaluate_workbook,
        export_ods,
        export_xlsx,
        import_ods,
        import_xlsx,
        normalize_workbook,
        validation_check,
        validation_rule_from_spec,
        validation_warning,
    )
    stop = conditional_rule_from_spec({
        "range": "C1:C3", "kind": "cell_is",
        "operator": "greater_than", "value": "40",
        "fill": "#ffc7ce", "stopIfTrue": True})
    assert "error" not in stop, stop
    assert stop["rule"]["stop_if_true"] is True
    warn = validation_rule_from_spec({
        "range": "A1:A5", "kind": "whole", "operator": "between",
        "value": "1", "value2": "10", "errorStyle": "warning",
        "error": "Outside 1 to 10."})
    assert "error" not in warn, warn
    assert warn["rule"]["error_style"] == "warning"
    wb = _book()
    wb["sheets"][0]["conditional"] = [
        stop["rule"],
        {"range": "C1:C3", "kind": "cell_is",
         "operator": "greater_than", "values": ["10"],
         "font": "#006100", "bold": True}]
    wb["sheets"][0]["validations"] = [warn["rule"]]
    wb = normalize_workbook(wb)
    sheet = wb["sheets"][0]
    styles = conditional_styles(sheet, evaluate_workbook(wb)[0], wb)
    # C1=50 matches the stop rule: the lower rule never applies.
    assert styles["C1"] == {"fill": "#ffc7ce"}
    assert "C3" not in styles  # 5 matches neither
    # Warning style never blocks; it warns.
    assert validation_check(sheet, "A2", "50", wb) is None
    assert "Outside 1 to 10" in validation_warning(
        sheet, "A2", "50", wb)
    assert validation_warning(sheet, "A2", "5", wb) is None
    for fmt, data, importer in (
            ("xlsx", export_xlsx(wb), import_xlsx),
            ("ods", export_ods(wb, "Entry")[0], import_ods)):
        back = importer(data)["sheets"][0]
        assert back["validations"][0].get("error_style") == \
            "warning", (fmt, back["validations"])
        if fmt == "xlsx":
            assert back["conditional"][0].get("stop_if_true") is True
    # ODS cannot carry stop-if-true (LibreOffice drops it): named.
    _data, note = export_ods(wb, "Entry")
    assert "stop" in note.lower(), note


# --------------------------------------------------- ODS spellings
def test_ods_bounds_and_cross_sheet_spellings():
    from backend.spreadsheet import (
        _ods_conditional_rule,
        _ods_validation_rule,
        export_ods,
        import_ods,
        normalize_workbook,
    )
    # LibreOffice's own condition spellings import translated.
    assert _ods_validation_rule(
        "of:cell-content-is-date() and "
        "cell-content()>=DATE(2026;1;31)")["values"] == ["2026-01-31"]
    assert _ods_validation_rule(
        "of:cell-content-is-time() and "
        "cell-content()<TIME(17;0;0)")["values"] == ["17:00"]
    assert _ods_validation_rule(
        "of:cell-content-is-whole-number() and "
        "cell-content()<=[.$B$1]")["values"] == ["$B$1"]
    assert _ods_validation_rule(
        "of:cell-content-is-decimal-number() and "
        "cell-content-is-between([.$B$1],SUM([.$B$1:.$B$2]))"
    )["values"] == ["$B$1", "SUM($B$1:$B$2)"]
    assert _ods_conditional_rule(">[.$B$1]")["values"] == ["$B$1"]
    assert _ods_validation_rule(
        "of:cell-content-is-in-list([$'My Lists'.$A$1:.$A$2])"
    )["values"] == ["'My Lists'!$A$1:$A$2"]
    # Sangam's ODS export uses those spellings and round-trips.
    wb = _book()
    wb["sheets"][0]["validations"] = [
        {"range": "A1:A5", "kind": "list", "source": "range",
         "values": ["'My Lists'!$A$1:$A$4"]},
        {"range": "D1:D5", "kind": "date",
         "operator": "greater_than_or_equal",
         "values": ["2026-01-31"]},
        {"range": "E1:E5", "kind": "whole",
         "operator": "less_than_or_equal", "values": ["$B$1"]}]
    wb["sheets"][0]["conditional"] = [
        {"range": "C1:C3", "kind": "cell_is",
         "operator": "greater_than", "values": ["$B$1"],
         "fill": "#ffc7ce"}]
    wb = normalize_workbook(wb)
    data, _note = export_ods(wb, "Entry")
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        content = archive.read("content.xml").decode("utf-8")
    assert "DATE(2026;1;31)" in content
    assert "[.$B$1]" in content
    back = import_ods(data)["sheets"][0]
    by_range = {r["range"]: r for r in back["validations"]}
    assert by_range["A1:A5"]["values"] == ["'My Lists'!$A$1:$A$4"]
    assert by_range["D1:D5"]["values"] == ["2026-01-31"]
    assert by_range["E1:E5"]["values"] == ["$B$1"]
    assert back["conditional"][0]["values"] == ["$B$1"]


def test_time_and_now_functions():
    from backend.spreadsheet import evaluate_workbook, normalize_workbook
    wb = _book()
    wb["sheets"][0]["cells"].update({
        "A5": {"v": "=TIME(17,30,0)"}, "A6": {"v": "=NOW()"},
        "A7": {"v": "=TIME(25,0,0)"}})
    values = evaluate_workbook(normalize_workbook(wb))[0]
    assert abs(values["A5"] - 17.5 / 24) < 1e-9
    assert values["A6"] is not None
    # P30-OFFICE: TIME rolls past midnight like Excel, so
    # TIME(25,0,0) is 01:00, not an error.
    assert abs(values["A7"] - 1 / 24) < 1e-9


# ------------------------------------------------------------ JS twin
def test_js_mirror_cross_sheet_expressions_and_styles():
    script = """
import { buildConditionalRule, conditionalRuleSpec,
  buildValidationRule, validationRuleSpec, validationCheck,
  validationWarning, listOptions, normalizeWorkbook,
  evaluateWorkbook, conditionalStyles }
  from './mainfiles/frontend/js/features/create/spreadsheet_core.js';
const wbIn = JSON.parse(process.argv[1]);
const cross = buildValidationRule({range: 'A1:A5', kind: 'list',
  sourceRange: "'My Lists'!A1:A4", sheetName: 'Entry',
  sheetNames: ['Entry', 'My Lists']});
const unknown = buildValidationRule({range: 'A1:A5', kind: 'list',
  sourceRange: 'Nope!A1:A3', sheetName: 'Entry',
  sheetNames: ['Entry', 'My Lists']});
const expr = buildValidationRule({range: 'A1:A5', kind: 'whole',
  operator: 'less_than_or_equal', value: '=$B$1'});
const warn = buildValidationRule({range: 'A1:A5', kind: 'whole',
  operator: 'between', value: '1', value2: '10',
  errorStyle: 'warning', error: 'Outside 1 to 10.'});
const cellIs = buildConditionalRule({range: 'C1:C3',
  kind: 'cell_is', operator: 'greater_than', value: '=$B$1',
  fill: '#ffc7ce', stopIfTrue: true});
const icons = buildConditionalRule({range: 'C1:C3',
  kind: 'icon_set', iconSet: '3Stars', thresholdType: 'formula',
  thresholds: '=0; =$B$1; =SUM($B$1:$B$2)*5'});
let wb = normalizeWorkbook(wbIn);
wb.sheets[0].validations = [cross.rule];
wb.sheets[0].conditional = [cellIs.rule, icons.rule,
  {range: 'C1:C3', kind: 'cell_is', operator: 'greater_than',
   values: ['10'], font: '#006100', bold: true}];
wb = normalizeWorkbook(wb);
const sheet = wb.sheets[0];
const styles = conditionalStyles(sheet, evaluateWorkbook(wb)[0], wb);
console.log(JSON.stringify({
  crossValues: cross.rule?.values, unknown: unknown.error,
  exprValues: expr.rule?.values,
  warnStyle: warn.rule?.error_style,
  options: listOptions(sheet, cross.rule, wb),
  good: validationCheck(sheet, 'A2', 'Blue', wb),
  bad: validationCheck(sheet, 'A2', '10', wb),
  warnCheck: (() => { const w2 = normalizeWorkbook(wbIn);
    w2.sheets[0].validations = [warn.rule];
    const b = normalizeWorkbook(w2);
    return [validationCheck(b.sheets[0], 'A2', '50', b),
      validationWarning(b.sheets[0], 'A2', '50', b)]; })(),
  cellIsValues: cellIs.rule?.values,
  stop: cellIs.rule?.stop_if_true,
  iconThresholds: icons.rule?.thresholds,
  c1: styles.C1, c3icon: styles.C3?.icon?.index,
  crossSpec: validationRuleSpec(cross.rule),
  exprSpec: validationRuleSpec(expr.rule),
  cellIsSpec: conditionalRuleSpec(cellIs.rule),
  iconSpec: conditionalRuleSpec(icons.rule),
}));
"""
    out = subprocess.run(
        ["node", "--input-type=module", "-e", script,
         json.dumps(_book())],
        check=False, cwd=_ROOT, capture_output=True, text=True,
        timeout=60)
    assert out.returncode == 0, out.stderr
    got = json.loads(out.stdout.strip().splitlines()[-1])
    assert got["crossValues"] == ["'My Lists'!$A$1:$A$4"]
    assert "Nope" in got["unknown"]
    assert got["exprValues"] == ["$B$1"]
    assert got["warnStyle"] == "warning"
    assert got["options"] == ["Red", "Green", "Blue", "42"]
    assert got["good"] is None
    assert "one of" in got["bad"]
    assert got["warnCheck"][0] is None
    assert "Outside 1 to 10" in got["warnCheck"][1]
    assert got["cellIsValues"] == ["$B$1"]
    assert got["stop"] is True
    assert got["iconThresholds"][1] == {
        "type": "formula", "value": "$B$1"}
    # Stop-if-true: C1 matches the first rule, so neither the
    # icon rule nor the bold rule below it applies there.
    assert got["c1"] == {"fill": "#ffc7ce"}
    assert got["c3icon"] == 0
    assert got["crossSpec"]["sourceRange"] == "'My Lists'!$A$1:$A$4"
    assert got["exprSpec"]["value"] == "=$B$1"
    assert got["cellIsSpec"]["value"] == "=$B$1"
    assert got["cellIsSpec"]["stopIfTrue"] is True
    assert got["iconSpec"]["iconSet"] == "3Stars"
    assert got["iconSpec"]["thresholdType"] == "formula"


def test_grid_ui_offers_new_authoring_plainly():
    ui = (_ROOT / "mainfiles/frontend/js/features/create"
          / "spreadsheet.js").read_text(encoding="utf-8")
    for needle in ("Stars (3)", "Triangles (3)", "Boxes (5)",
                   "another sheet", "Warn but allow",
                   "Stop checking lower rules",
                   "formulas, separated by semicolons",
                   "validationWarning"):
        assert needle in ui, needle
    css = (_ROOT / "mainfiles/frontend/css/style.css").read_text(
        encoding="utf-8")
    assert "sheet-valid" not in css.replace("sheet-valid-list", "")
    assert "sheet-rules" not in css
