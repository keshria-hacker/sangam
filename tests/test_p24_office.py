"""P24-OFFICE: sheet-import leftovers — merges, hidden rows/columns,
data validation and conditional formatting survive XLSX/ODS import,
render honestly, are enforced in the grid, and export back.

Fixtures are built in-test (openpyxl for XLSX, Sangam's own ODS
exporter plus hand-written ODS XML for the shapes LibreOffice
writes); the LibreOffice headless round-trip was verified live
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


def _wb(cells, **sheet):
    return {"sangam_sheet": 1, "active": 0,
            "sheets": [{"name": "Data", "cells": cells, **sheet}]}


def _rich_sheet(**over):
    sheet = {
        "merges": ["A1:C1"],
        "hidden_rows": [4],
        "hidden_cols": [4],
        "validations": [
            {"range": "C3:C5", "kind": "list",
             "values": ["A", "B", "C"], "allow_blank": True,
             "prompt_title": "Grade", "prompt": "Pick a grade",
             "error_title": "Bad grade", "error": "Use A, B or C"},
            {"range": "B3:B5", "kind": "whole", "operator": "between",
             "values": ["0", "100"]},
        ],
        "conditional": [
            {"range": "B3:B5", "kind": "cell_is",
             "operator": "greater_than", "values": ["50"],
             "fill": "#c6efce", "font": "#006100", "bold": True},
            {"range": "A3:A5", "kind": "formula",
             "values": ["$B3<50"], "fill": "#ffc7ce"},
        ],
    }
    sheet.update(over)
    return sheet


def _rich_wb():
    cells = {"A1": {"v": "Merged title"}, "A2": {"v": "Name"},
             "B2": {"v": "Score"}, "C2": {"v": "Grade"},
             "D2": {"v": "Secret"}}
    for row, (name, score, grade) in enumerate(
            [("Ram", "80", "A"), ("Sita", "40", "B"),
             ("Asha", "95", "A")], 3):
        cells[f"A{row}"] = {"v": name}
        cells[f"B{row}"] = {"v": score}
        cells[f"C{row}"] = {"v": grade}
        cells[f"D{row}"] = {"v": "x"}
    return _wb(cells, **_rich_sheet())


def _xlsx_bytes(build) -> bytes:
    from openpyxl import Workbook
    book = Workbook()
    build(book)
    buf = io.BytesIO()
    book.save(buf)
    return buf.getvalue()


def _rich_xlsx() -> bytes:
    from openpyxl.formatting.rule import CellIsRule, FormulaRule
    from openpyxl.styles import Font, PatternFill
    from openpyxl.worksheet.datavalidation import DataValidation

    def build(book):
        ws = book.active
        ws.title = "Data"
        ws["A1"] = "Merged title"
        ws.merge_cells("A1:C1")
        for row, values in enumerate(
                [("Name", "Score", "Grade", "Secret"),
                 ("Ram", 80, "A", "x"), ("Sita", 40, "B", "x"),
                 ("Asha", 95, "A", "x")], 2):
            for col, value in enumerate(values, 1):
                ws.cell(row, col, value)
        ws.row_dimensions[4].hidden = True
        ws.column_dimensions.group("D", "E", hidden=True)
        dv = DataValidation(
            type="list", formula1='"A,B,C"', allow_blank=True,
            promptTitle="Grade", prompt="Pick a grade",
            errorTitle="Bad grade", error="Use A, B or C")
        ws.add_data_validation(dv)
        dv.add("C3:C5")
        dv2 = DataValidation(type="whole", operator="between",
                             formula1="0", formula2="100")
        ws.add_data_validation(dv2)
        dv2.add("B3:B5")
        ws.conditional_formatting.add("B3:B5", CellIsRule(
            operator="greaterThan", formula=["50"],
            fill=PatternFill("solid", fgColor="C6EFCE"),
            font=Font(color="006100", bold=True)))
        ws.conditional_formatting.add("A3:A5", FormulaRule(
            formula=["$B3<50"],
            fill=PatternFill("solid", fgColor="FFC7CE")))
    return _xlsx_bytes(build)


# ------------------------------------------------------------------ model
def test_normalize_carries_and_bounds_layout_and_rules():
    from backend.spreadsheet import normalize_workbook
    wb = normalize_workbook(_wb({"A1": {"v": "t"}}, **_rich_sheet(
        merges=["C1:A1", "A1:B2", "A1:A1", "junk", "E5:F5"],
        hidden_rows=[4, 4, 0, 99999, "3"],
        hidden_cols=[4, 4, -1, 201],
        validations=[
            {"range": "C3:C5", "kind": "list", "values": ["A", "B"]},
            {"range": "B3:B5", "kind": "whole", "operator": "between",
             "values": ["0", "100"]},
            {"range": "B3", "kind": "bogus", "values": ["1"]},
            {"range": "junk", "kind": "whole", "values": ["1"]},
        ],
        conditional=[
            {"range": "B3:B5", "kind": "cell_is",
             "operator": "greater_than", "values": ["50"],
             "fill": "#C6EFCE", "font": "red", "bold": True},
            {"range": "A3:A5", "kind": "formula", "values": ["$B3<50"],
             "fill": "#ffc7ce"},
        ])))
    sheet = wb["sheets"][0]
    # Reversed merge normalises; the overlapping and single-cell
    # merges drop (first one wins), junk drops.
    assert sheet["merges"] == ["A1:C1", "E5:F5"]
    assert sheet["hidden_rows"] == [4]
    assert sheet["hidden_cols"] == [4]
    assert [v["kind"] for v in sheet["validations"]] == ["list", "whole"]
    cond = sheet["conditional"][0]
    assert cond["fill"] == "#c6efce" and "font" not in cond
    assert cond["bold"] is True
    # Plain sheets stay byte-identical to the old shape.
    plain = normalize_workbook(_wb({"A1": {"v": "x"}}))["sheets"][0]
    for key in ("merges", "hidden_rows", "hidden_cols",
                "validations", "conditional"):
        assert key not in plain


def test_structural_edits_move_layout_and_rules():
    from backend.spreadsheet import delete_col, insert_row
    wb = insert_row(_rich_wb(), 0, 3)
    sheet = wb["sheets"][0]
    assert sheet["merges"] == ["A1:C1"]
    assert sheet["hidden_rows"] == [5]
    assert sheet["validations"][0]["range"] == "C4:C6"
    assert sheet["conditional"][0]["range"] == "B4:B6"
    wb = delete_col(_rich_wb(), 0, 4)
    sheet = wb["sheets"][0]
    assert "hidden_cols" not in sheet
    assert sheet["merges"] == ["A1:C1"]


# ------------------------------------------------------------------- XLSX
def test_xlsx_import_keeps_merges_hidden_validation_conditional():
    from backend.spreadsheet import import_xlsx
    sheet = import_xlsx(_rich_xlsx())["sheets"][0]
    assert sheet["merges"] == ["A1:C1"]
    assert sheet["hidden_rows"] == [4]
    assert sheet["hidden_cols"] == [4, 5]  # grouped D:E expands
    by_kind = {v["kind"]: v for v in sheet["validations"]}
    assert by_kind["list"]["range"] == "C3:C5"
    assert by_kind["list"]["values"] == ["A", "B", "C"]
    assert by_kind["list"]["allow_blank"] is True
    assert by_kind["list"]["prompt"] == "Pick a grade"
    assert by_kind["list"]["error"] == "Use A, B or C"
    assert by_kind["whole"]["operator"] == "between"
    assert by_kind["whole"]["values"] == ["0", "100"]
    cond = {c["kind"]: c for c in sheet["conditional"]}
    assert cond["cell_is"]["range"] == "B3:B5"
    assert cond["cell_is"]["operator"] == "greater_than"
    assert cond["cell_is"]["values"] == ["50"]
    assert cond["cell_is"]["fill"] == "#c6efce"
    assert cond["cell_is"]["font"] == "#006100"
    assert cond["cell_is"]["bold"] is True
    assert cond["formula"]["values"] == ["$B3<50"]
    assert cond["formula"]["fill"] == "#ffc7ce"


def test_xlsx_export_restores_layout_and_rules():
    from backend.spreadsheet import export_xlsx, import_xlsx
    data = export_xlsx(_rich_wb())
    from openpyxl import load_workbook
    ws = load_workbook(io.BytesIO(data))["Data"]
    assert [str(r) for r in ws.merged_cells.ranges] == ["A1:C1"]
    assert ws.row_dimensions[4].hidden is True
    assert ws.column_dimensions["D"].hidden is True
    kinds = {dv.type for dv in ws.data_validations.dataValidation}
    assert kinds == {"list", "whole"}
    rules = [rule for cf in ws.conditional_formatting
             for rule in ws.conditional_formatting[cf]]
    assert {r.type for r in rules} == {"cellIs", "expression"}
    back = import_xlsx(data)["sheets"][0]
    assert back["merges"] == ["A1:C1"]
    assert back["hidden_rows"] == [4] and back["hidden_cols"] == [4]
    assert {v["kind"] for v in back["validations"]} == {"list", "whole"}
    assert {c["kind"] for c in back["conditional"]} == \
        {"cell_is", "formula"}


def test_xlsx_validation_and_conditional_kinds_round_trip():
    from backend.spreadsheet import export_xlsx, import_xlsx
    wb = _wb({"A1": {"v": "yes"}, "A2": {"v": "no"}, "A3": {"v": "maybe"}},
             validations=[
                 {"range": "B1:B3", "kind": "decimal",
                  "operator": "between", "values": ["1.5", "9.5"]},
                 {"range": "C1:C3", "kind": "date",
                  "operator": "between",
                  "values": ["2026-01-01", "2026-12-31"]},
                 {"range": "D1:D3", "kind": "time",
                  "operator": "greater_than", "values": ["09:00"]},
                 {"range": "E1:E3", "kind": "text_length",
                  "operator": "less_than_or_equal", "values": ["10"]},
                 {"range": "F1:F3", "kind": "custom",
                  "values": ["B1>0"]},
                 {"range": "G1:G3", "kind": "list",
                  "values": ["$A$1:$A$3"], "source": "range"},
             ],
             conditional=[
                 {"range": "A1:A3", "kind": "text",
                  "operator": "contains", "values": ["ye"],
                  "fill": "#fff2cc"},
                 {"range": "B1:B3", "kind": "duplicate",
                  "fill": "#fff2cc"},
                 {"range": "C1:C3", "kind": "cell_is",
                  "operator": "between", "values": ["2", "5"],
                  "fill": "#ddebf7"},
                 {"range": "D1:D3", "kind": "cell_is",
                  "operator": "equal", "values": ['"done"'],
                  "fill": "#e2efda"},
             ])
    back = import_xlsx(export_xlsx(wb))["sheets"][0]
    vals = {v["range"]: v for v in back["validations"]}
    assert vals["B1:B3"]["kind"] == "decimal"
    assert vals["C1:C3"]["values"] == ["2026-01-01", "2026-12-31"]
    assert vals["D1:D3"]["kind"] == "time"
    assert vals["E1:E3"]["kind"] == "text_length"
    assert vals["F1:F3"]["kind"] == "custom"
    assert vals["G1:G3"]["source"] == "range"
    cond = {c["range"]: c for c in back["conditional"]}
    assert cond["A1:A3"]["kind"] == "text"
    assert cond["A1:A3"]["values"] == ["ye"]
    assert cond["B1:B3"]["kind"] == "duplicate"
    assert cond["C1:C3"]["operator"] == "between"
    assert cond["D1:D3"]["values"] == ['"done"']


# -------------------------------------------------------------------- ODS
def test_ods_round_trip_keeps_layout_and_rules():
    from backend.spreadsheet import export_ods, import_ods
    data, note = export_ods(_rich_wb(), "Rich")
    assert note == ""
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        content = zf.read("content.xml").decode(encoding="utf-8")
    assert 'table:number-columns-spanned="3"' in content
    assert "covered-table-cell" in content
    assert 'table:visibility="collapse"' in content
    assert "content-validation" in content
    assert "conditional-format" in content
    back = import_ods(data)["sheets"][0]
    assert back["merges"] == ["A1:C1"]
    assert back["hidden_rows"] == [4]
    assert back["hidden_cols"] == [4]
    by_kind = {v["kind"]: v for v in back["validations"]}
    assert by_kind["list"]["range"] == "C3:C5"
    assert by_kind["list"]["values"] == ["A", "B", "C"]
    assert by_kind["list"]["prompt"] == "Pick a grade"
    assert by_kind["whole"]["operator"] == "between"
    assert by_kind["whole"]["values"] == ["0", "100"]
    cond = {c["kind"]: c for c in back["conditional"]}
    assert cond["cell_is"]["range"] == "B3:B5"
    assert cond["cell_is"]["operator"] == "greater_than"
    assert cond["cell_is"]["fill"] == "#c6efce"
    assert cond["cell_is"]["font"] == "#006100"
    assert cond["formula"]["values"] == ["$B3<50"]


def test_ods_import_reads_libreoffice_shapes():
    """The exact shapes LibreOffice wrote for the rich sheet
    (calcext conditional ranges, named validations, spanned merge,
    collapse visibility), trimmed to the essentials."""
    from backend.odf import NS, package
    content = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<office:document-content {NS} office:version="1.2">'
        "<office:automatic-styles>"
        '<style:style style:name="ce2" style:family="table-cell">'
        '<style:map style:condition="cell-content()&gt;50" '
        'style:apply-style-name="ConditionalStyle_5f_1" '
        'style:base-cell-address="Data.B3"/></style:style>'
        "</office:automatic-styles>"
        "<office:body><office:spreadsheet>"
        "<table:content-validations>"
        '<table:content-validation table:name="val1" '
        'table:condition="of:cell-content-is-whole-number() and '
        'cell-content-is-between(0,100)" '
        'table:allow-empty-cell="false" '
        'table:base-cell-address="Data.B3"/>'
        '<table:content-validation table:name="val2" '
        'table:condition="of:cell-content-is-in-list('
        '&quot;A&quot;;&quot;B&quot;;&quot;C&quot;)" '
        'table:allow-empty-cell="true" '
        'table:base-cell-address="Data.C3">'
        '<table:help-message table:title="Grade" '
        'table:display="false"><text:p>Pick a grade</text:p>'
        "</table:help-message>"
        '<table:error-message table:message-type="stop" '
        'table:title="Bad grade" table:display="false">'
        "<text:p>Use A, B or C</text:p></table:error-message>"
        "</table:content-validation>"
        "</table:content-validations>"
        '<table:table table:name="Data">'
        "<table:table-column/><table:table-column/>"
        "<table:table-column/>"
        '<table:table-column table:visibility="collapse"/>'
        "<table:table-row>"
        '<table:table-cell table:number-columns-spanned="3" '
        'office:value-type="string"><text:p>Title</text:p>'
        "</table:table-cell><table:covered-table-cell/>"
        "<table:covered-table-cell/>"
        '<table:table-cell office:value-type="string">'
        "<text:p>Secret</text:p></table:table-cell></table:table-row>"
        "<table:table-row>"
        '<table:table-cell office:value-type="string">'
        "<text:p>Ram</text:p></table:table-cell>"
        '<table:table-cell table:content-validation-name="val1" '
        'office:value-type="float" office:value="80">'
        "<text:p>80</text:p></table:table-cell>"
        '<table:table-cell table:content-validation-name="val2" '
        'office:value-type="string"><text:p>A</text:p>'
        "</table:table-cell></table:table-row>"
        '<table:table-row table:visibility="collapse">'
        '<table:table-cell office:value-type="string">'
        "<text:p>Sita</text:p></table:table-cell>"
        '<table:table-cell table:content-validation-name="val1" '
        'office:value-type="float" office:value="40">'
        "<text:p>40</text:p></table:table-cell>"
        '<table:table-cell table:content-validation-name="val2" '
        'office:value-type="string"><text:p>B</text:p>'
        "</table:table-cell></table:table-row>"
        "<calcext:conditional-formats>"
        '<calcext:conditional-format '
        'calcext:target-range-address="Data.B2:Data.B3">'
        '<calcext:condition '
        'calcext:apply-style-name="ConditionalStyle_1" '
        'calcext:value="&gt;50" calcext:base-cell-address="Data.B2"/>'
        "</calcext:conditional-format>"
        "</calcext:conditional-formats>"
        "</table:table></office:spreadsheet></office:body>"
        "</office:document-content>")
    styles = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<office:document-styles {NS} office:version="1.2">'
        "<office:styles>"
        '<style:style style:name="ConditionalStyle_5f_1" '
        'style:display-name="ConditionalStyle_1" '
        'style:family="table-cell">'
        '<style:table-cell-properties fo:background-color="#c6efce"/>'
        '<style:text-properties fo:color="#006100" '
        'fo:font-weight="bold"/></style:style>'
        "</office:styles></office:document-styles>")
    sheet = __import__("backend.spreadsheet", fromlist=["import_ods"]) \
        .import_ods(package("ods", content, styles, "Data"))["sheets"][0]
    assert sheet["merges"] == ["A1:C1"]
    assert sheet["hidden_rows"] == [3]
    assert sheet["hidden_cols"] == [4]
    by_kind = {v["kind"]: v for v in sheet["validations"]}
    assert by_kind["whole"]["range"] == "B2:B3"
    assert by_kind["whole"]["values"] == ["0", "100"]
    assert by_kind["list"]["range"] == "C2:C3"
    assert by_kind["list"]["values"] == ["A", "B", "C"]
    assert by_kind["list"]["allow_blank"] is True
    assert by_kind["list"]["prompt"] == "Pick a grade"
    cond = sheet["conditional"][0]
    assert cond["range"] == "B2:B3"
    assert cond["operator"] == "greater_than"
    assert cond["values"] == ["50"]
    assert cond["fill"] == "#c6efce" and cond["font"] == "#006100"
    assert cond["bold"] is True


# ------------------------------------------------------- rules in action
def test_validation_check_and_description_are_plain():
    from backend.spreadsheet import (
        normalize_workbook,
        validation_check,
        validation_description,
    )
    sheet = normalize_workbook(_rich_wb())["sheets"][0]
    whole, lst = sheet["validations"][1], sheet["validations"][0]
    assert validation_check(sheet, "B3", "80") is None
    assert "whole number" in validation_check(sheet, "B3", "101")
    assert "whole number" in validation_check(sheet, "B3", "abc")
    assert validation_check(sheet, "C3", "B") is None
    assert "A, B, C" in validation_check(sheet, "C3", "Z")
    assert validation_check(sheet, "A3", "anything") is None
    assert "whole number" in validation_description(whole)
    assert "one of" in validation_description(lst)


def test_conditional_style_applies_live():
    from backend.spreadsheet import conditional_style, evaluate_workbook
    wb = _rich_wb()
    sheet = wb["sheets"][0]
    values = evaluate_workbook(wb)[0]
    assert conditional_style(sheet, values, "B3")["fill"] == "#c6efce"
    assert conditional_style(sheet, values, "B4") == {}
    # Formula rule: Sita's name lights up because B4 < 50.
    assert conditional_style(sheet, values, "A4")["fill"] == "#ffc7ce"
    assert conditional_style(sheet, values, "A3") == {}


def test_export_notes_name_what_each_format_cannot_carry():
    from backend.document_export import export_document
    from backend.spreadsheet import serialize_workbook
    content = serialize_workbook(_rich_wb())
    csv_note = export_document("Book", content, "sheet", "csv").note
    for word in ("merged", "hidden", "rules", "highlight"):
        assert word in csv_note, csv_note
    # Excel and ODS carry all four, so no note.
    assert export_document("Book", content, "sheet", "xlsx").note == ""
    assert export_document("Book", content, "sheet", "ods").note == ""


# ------------------------------------------------------------- JS mirror
def test_js_core_preserves_layout_rules_and_checks_them():
    script = """
import { conditionalStyle, insertRow, parseWorkbook,
  serializeWorkbook, validationCheck }
  from './mainfiles/frontend/js/features/create/spreadsheet_core.js';
import { evaluateWorkbook }
  from './mainfiles/frontend/js/features/create/spreadsheet_core.js';
const wb = parseWorkbook(JSON.stringify({sangam_sheet:1,sheets:[
 {name:'Data',merges:['A1:C1'],hidden_rows:[4],hidden_cols:[4],
  validations:[{range:'B3:B5',kind:'whole',operator:'between',
    values:['0','100']},
   {range:'C3:C5',kind:'list',values:['A','B','C']}],
  conditional:[{range:'B3:B5',kind:'cell_is',
    operator:'greater_than',values:['50'],fill:'#c6efce'}],
  cells:{A1:{v:'Title'},B3:{v:'80'},B4:{v:'40'}}}]}));
const sheet = wb.sheets[0];
const vals = evaluateWorkbook(wb)[0];
const moved = insertRow(wb, 0, 3).sheets[0];
console.log(JSON.stringify({
  round: JSON.parse(serializeWorkbook(wb)).sheets[0],
  bad: validationCheck(sheet, 'B3', '101'),
  good: validationCheck(sheet, 'B3', '80'),
  listBad: validationCheck(sheet, 'C3', 'Z'),
  style3: conditionalStyle(sheet, vals, 'B3'),
  style4: conditionalStyle(sheet, vals, 'B4'),
  movedRange: moved.validations[0].range,
  movedHidden: moved.hidden_rows,
}));
"""
    out = subprocess.run(["node", "--input-type=module", "-e", script],
                         check=False, cwd=_ROOT, capture_output=True,
                         text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    got = json.loads(out.stdout.strip().splitlines()[-1])
    assert got["round"]["merges"] == ["A1:C1"]
    assert got["round"]["hidden_rows"] == [4]
    assert got["round"]["hidden_cols"] == [4]
    assert "whole number" in got["bad"]
    assert got["good"] is None
    assert "A, B, C" in got["listBad"]
    assert got["style3"]["fill"] == "#c6efce"
    assert got["style4"] == {}
    assert got["movedRange"] == "B4:B6"
    assert got["movedHidden"] == [5]


def test_grid_ui_renders_merges_hidden_rules_and_unhide():
    """Static pins on the grid surface (browser probe in the batch
    record covers the live behaviour)."""
    ui = (_ROOT / "mainfiles/frontend/js/features/create"
          / "spreadsheet.js").read_text(encoding="utf-8")
    for needle in ("colspan", "rowspan", "Show hidden rows/columns",
                   "Merge cells", "Unmerge", "Hide row", "Hide column",
                   "validationCheck", "conditionalStyle",
                   "sheet-valid-list"):
        assert needle in ui, needle


def test_sort_refuses_merges_and_fill_skips_covered_cells():
    import pytest
    from backend.spreadsheet import (
        SpreadsheetError,
        fill_range,
        sort_range,
    )
    wb = _rich_wb()
    with pytest.raises(SpreadsheetError, match="merged"):
        sort_range(wb, 0, "A1:C5", 2)
    filled = fill_range(
        _wb({"A1": {"v": "Title"}, "A2": {"v": "x"}},
            merges=["A1:C1"]),
        0, "A2", "A1:C1")
    cells = filled["sheets"][0]["cells"]
    # The merge top-left fills; covered cells stay empty, so no
    # value hides under the merge.
    assert cells["A1"]["v"] == "x"
    assert "B1" not in cells and "C1" not in cells


def test_covered_values_and_comma_lists_are_named_in_notes():
    from backend.document_export import export_document
    from backend.spreadsheet import export_ods, serialize_workbook
    wb = _wb({"A1": {"v": "Title"}, "B1": {"v": "hidden value"}},
             merges=["A1:C1"],
             validations=[{"range": "A2:A3", "kind": "list",
                           "values": ["yes, please", "no"]}])
    _data, ods_note = export_ods(wb, "T")
    assert "inside merged cells" in ods_note
    xlsx_note = export_document(
        "Book", serialize_workbook(wb), "sheet", "xlsx").note
    assert "inside merged cells" in xlsx_note
    assert "commas" in xlsx_note
    html_note = export_document(
        "Book", serialize_workbook(_rich_wb()), "sheet", "html").note
    assert "merged" in html_note and "hidden" in html_note


def test_ods_style_map_only_conditional_import():
    """ODS writers without calcext: style:map on the cells in the
    range is read and coalesced back into a range."""
    from backend.odf import NS, package
    from backend.spreadsheet import import_ods
    content = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<office:document-content {NS} office:version="1.2">'
        "<office:automatic-styles>"
        '<style:style style:name="ce9" style:family="table-cell">'
        '<style:map style:condition="cell-content()&gt;50" '
        'style:apply-style-name="good" '
        'style:base-cell-address="Data.B2"/></style:style>'
        '<style:style style:name="good" style:family="table-cell">'
        '<style:table-cell-properties fo:background-color="#c6efce"/>'
        "</style:style>"
        "</office:automatic-styles>"
        "<office:body><office:spreadsheet>"
        '<table:table table:name="Data">'
        "<table:table-row><table:table-cell "
        'office:value-type="string"><text:p>Name</text:p>'
        "</table:table-cell><table:table-cell "
        'office:value-type="string"><text:p>Score</text:p>'
        "</table:table-cell></table:table-row>"
        "<table:table-row><table:table-cell "
        'office:value-type="string"><text:p>Ram</text:p>'
        '</table:table-cell><table:table-cell table:style-name="ce9" '
        'office:value-type="float" office:value="80">'
        "<text:p>80</text:p></table:table-cell></table:table-row>"
        "<table:table-row><table:table-cell "
        'office:value-type="string"><text:p>Sita</text:p>'
        '</table:table-cell><table:table-cell table:style-name="ce9" '
        'office:value-type="float" office:value="40">'
        "<text:p>40</text:p></table:table-cell></table:table-row>"
        "</table:table></office:spreadsheet></office:body>"
        "</office:document-content>")
    styles = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<office:document-styles {NS} office:version="1.2">'
        "<office:styles/></office:document-styles>")
    sheet = import_ods(package("ods", content, styles, "Data")) \
        ["sheets"][0]
    cond = sheet["conditional"][0]
    assert cond["range"] == "B2:B3"
    assert cond["operator"] == "greater_than"
    assert cond["fill"] == "#c6efce"
