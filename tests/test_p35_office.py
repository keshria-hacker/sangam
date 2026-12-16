"""P35-OFFICE: the Phase 34 office leftovers that could close.

Phase 34 left four named gaps: XLSX export did not rewrite
LET/LAMBDA variables to Excel's ``_xlpm.`` spelling, a hidden
defined name lost its hidden flag in ODS, a workbook name
containing a dot (``My.Name``) used as an ODS checking-rule
list source read back sheet-qualified (``My!Name``, pointing
nowhere), and a chart whose series title is literal words
(not a heading cell) could not re-link to a named table that
includes its heading row. All four close here.

Ground truth: LibreOffice 24.2.7.2 headless conversions
(docs/planning/phase35/P35-OFFICE.md) — ``range-usable-as=
"hidden"`` is its hidden-name spelling, it reads ``My.Name``
as the workbook name, and it keeps a literal series title as
``loext:label-string``. LibreOffice still cannot calculate
LET/LAMBDA; the spelling is preserved and Sangam evaluates.
"""
from __future__ import annotations

import io
import os
import sys
import zipfile
from pathlib import Path

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _wb():
    return {"sangam_sheet": 1, "active": 0, "sheets": [
        {"name": "Data", "cells": {
            "A5": {"v": "Month"}, "B5": {"v": "Sales"},
            "A6": {"v": "Jan"}, "B6": {"v": "10"},
            "A7": {"v": "Feb"}, "B7": {"v": "20"},
            "D1": {"v": "red"}, "D2": {"v": "blue"}},
         "charts": [{"id": "c1", "kind": "bar", "title": "",
                     "range": "A5:B7"}]}],
        "names": [
            {"name": "Sales", "ref": "Data!$A$5:$B$7"},
            {"name": "My.Name", "ref": "Data!$D$1:$D$2"},
            {"name": "Secret", "ref": "Data!$D$1",
             "hidden": True},
            {"name": "DoubleIt", "ref": "LAMBDA(x,x*2)"}]}


def _rewrite_zip(data, member, old, new):
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as source, \
            zipfile.ZipFile(out, "w",
                            zipfile.ZIP_DEFLATED) as target:
        for info in source.infolist():
            payload = source.read(info.filename)
            if info.filename == member:
                text = payload.decode()
                assert old in text, (member, text[:400])
                payload = text.replace(old, new).encode()
            target.writestr(info, payload)
    return out.getvalue()


def test_xlsx_let_lambda_variables_gain_xlpm_spelling():
    from backend.spreadsheet import (
        evaluate_workbook,
        export_xlsx,
        import_xlsx,
    )
    wb = _wb()
    wb["sheets"][0]["cells"].update({
        "F1": {"v": "=LET(x,2,x*3)"},
        "F2": {"v": "=LAMBDA(y,[z],y+IF(ISOMITTED(z),10,z))(5)"},
        # Shadowing: the inner x is the lambda's, the argument
        # x is the LET's; both are variables, neither is a name.
        "F3": {"v": "=LET(x,2,LAMBDA(x,x+1)(x))"},
        # A string literal and a dotted defined name stay
        # untouched.
        "F4": {"v": '=LET(msg,"x",msg)'},
        "F9": {"v": "=My.Name"},
        "F5": {"v": "=LET(f,LAMBDA(x,x*2),f(3))"},
        # Already Excel's spelling: never _xlpm._xlpm.
        "F6": {"v": "=_xlfn.LET(_xlpm.x,2,_xlpm.x*3)"},
        "F7": {"v": "=MAP(B6:B7,LAMBDA(x,x*3))"},
        "H1": {"v": "=LET(x,1,x+1)"}})
    xlsx = export_xlsx(wb)
    with zipfile.ZipFile(io.BytesIO(xlsx)) as archive:
        sheet_xml = archive.read(
            "xl/worksheets/sheet1.xml").decode()
        book_xml = archive.read("xl/workbook.xml").decode()
    assert "_xlfn.LET(_xlpm.x,2,_xlpm.x*3)" in sheet_xml
    assert "[_xlpm.z]" in sheet_xml
    assert "_xlfn.ISOMITTED(_xlpm.z)" in sheet_xml
    assert "_xlfn.LAMBDA(_xlpm.x,_xlpm.x+1)(_xlpm.x)" in sheet_xml
    assert '"x"' in sheet_xml and "My.Name" in sheet_xml
    assert "_xlpm.My" not in sheet_xml
    assert "_xlpm.f(3)" in sheet_xml
    assert "_xlpm._xlpm" not in sheet_xml
    assert "_xlfn.MAP(B6:B7,_xlfn.LAMBDA(_xlpm.x,_xlpm.x*3))" \
        in sheet_xml
    # A defined-name LAMBDA rides the same spelling.
    assert "_xlfn.LAMBDA(_xlpm.x,_xlpm.x*2)" in book_xml
    back = import_xlsx(xlsx)
    values = evaluate_workbook(back)[0]
    assert [values[f"F{i}"] for i in range(1, 8)] == \
        [6, 15, 3, "x", 6, 6, 30]
    assert values["H1"] == 2


def test_xlsx_rule_formulas_gain_excel_spelling():
    from backend.spreadsheet import export_xlsx, import_xlsx
    wb = _wb()
    wb["sheets"][0]["validations"] = [{
        "range": "F1:F3", "kind": "custom",
        "values": ["=LET(x,F1,x>0)"]}]
    wb["sheets"][0]["conditional"] = [{
        "range": "F1:F3", "kind": "formula",
        "values": ["=LET(x,F1,x>0)"], "fill": "#ffcccc"}]
    xlsx = export_xlsx(wb)
    with zipfile.ZipFile(io.BytesIO(xlsx)) as archive:
        sheet_xml = archive.read(
            "xl/worksheets/sheet1.xml").decode()
    assert sheet_xml.count(
        "_xlfn.LET(_xlpm.x,F1,_xlpm.x&gt;0)") == 2
    back = import_xlsx(xlsx)
    assert back["sheets"][0]["validations"][0]["kind"] == "custom"
    assert back["sheets"][0]["conditional"][0]["kind"] == "formula"


def test_ods_hidden_name_round_trips_and_expression_is_named():
    from backend.spreadsheet import (
        export_notes,
        export_ods,
        import_ods,
    )
    wb = _wb()
    wb["names"].append({"name": "SecretFn",
                        "ref": "LAMBDA(x,x*2)", "hidden": True})
    ods, note = export_ods(wb)
    with zipfile.ZipFile(io.BytesIO(ods)) as archive:
        content = archive.read("content.xml").decode()
    assert 'table:name="Secret"' in content
    assert 'table:range-usable-as="hidden"' in content
    back = import_ods(ods)
    by_name = {e["name"]: e for e in back["names"]}
    assert by_name["Secret"].get("hidden") is True
    assert "hidden" not in by_name["Sales"]
    # A hidden formula name has no ODS spelling LibreOffice
    # reads: it still travels, and the note says it will show.
    assert "SecretFn" in by_name
    assert "SecretFn" in note and "hidden" in note
    assert any("SecretFn" in n
               for n in export_notes(wb, "ods"))


def test_ods_dotted_workbook_name_validation_source():
    from backend.spreadsheet import (
        export_ods,
        import_ods,
        validation_check,
    )
    wb = _wb()
    wb["sheets"][0]["validations"] = [{
        "range": "F1:F2", "kind": "list", "source": "name",
        "values": ["My.Name"]}]
    back = import_ods(export_ods(wb)[0])
    rule = back["sheets"][0]["validations"][0]
    assert rule["values"] == ["My.Name"], rule
    sheet = back["sheets"][0]
    assert validation_check(sheet, "F1", "red", back) is None
    problem = validation_check(sheet, "F1", "green", back)
    assert problem and "My.Name" in problem


def test_ods_sheet_local_dotted_name_still_reads_local():
    from backend.spreadsheet import export_ods, import_ods
    wb = _wb()
    wb["names"].append({"name": "My.List", "sheet": "Data",
                        "ref": "Data!$D$1:$D$2"})
    wb["sheets"][0]["validations"] = [{
        "range": "F1:F2", "kind": "list", "source": "name",
        "values": ["Data!My.List"]}]
    back = import_ods(export_ods(wb)[0])
    rule = back["sheets"][0]["validations"][0]
    assert rule["values"] == ["Data!My.List"], rule


def test_ods_chart_series_dotted_name_resolves():
    from backend.spreadsheet import (
        chart_data,
        export_ods,
        import_ods,
    )
    wb = _wb()
    wb["names"].append({"name": "My.Values",
                        "ref": "Data!$B$6:$B$7"})
    ods = _rewrite_zip(
        export_ods(wb)[0], "Object 1/content.xml",
        "Data.B6:Data.B7", "My.Values")
    back = import_ods(ods)
    chart = back["sheets"][0]["charts"][0]
    assert chart["name"] == "Sales", chart
    assert chart_data(back, 0, chart)["values"] == [10, 20]


def _literal_title_xlsx(title):
    """The workbook as an Excel file whose chart series title
    is typed words, values/categories below the heading row."""
    from backend.spreadsheet import export_xlsx
    from openpyxl import load_workbook
    from openpyxl.chart import BarChart, Reference
    from openpyxl.chart.series import SeriesLabel
    wb = _wb()
    wb["sheets"][0]["charts"] = []
    book = load_workbook(io.BytesIO(export_xlsx(wb)))
    ws = book["Data"]
    chart = BarChart()
    chart.add_data(Reference(ws, min_col=2, min_row=6, max_row=7),
                   titles_from_data=False)
    chart.set_categories(
        Reference(ws, min_col=1, min_row=6, max_row=7))
    if title is not None:
        chart.series[0].title = SeriesLabel(v=title)
    ws.add_chart(chart, "F5")
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def test_literal_series_title_relinks_named_heading_table():
    from backend.spreadsheet import chart_data, import_xlsx
    back = import_xlsx(_literal_title_xlsx("Sales"))
    chart = back["sheets"][0]["charts"][0]
    assert chart["name"] == "Sales", chart
    assert chart["range"] == "A5:B7", chart
    data = chart_data(back, 0, chart)
    assert data["labels"] == ["Jan", "Feb"]
    assert data["values"] == [10, 20]
    assert data["series"][0]["name"] == "Sales"


def test_literal_title_without_heading_match_stays_unlinked():
    from backend.spreadsheet import chart_data, import_xlsx
    # Typed words that are not the heading's words, and no
    # title at all: no evidence, no guess — the chart still
    # plots its cells exactly as before.
    for title in ("Revenue", None):
        back = import_xlsx(_literal_title_xlsx(title))
        chart = back["sheets"][0]["charts"][0]
        assert "name" not in chart, (title, chart)
        assert chart["range"] == "A6:B7", chart
        assert chart_data(back, 0, chart)["values"] == [10, 20]


def test_ods_literal_series_title_relinks():
    from backend.spreadsheet import (
        chart_data,
        export_ods,
        import_ods,
    )
    # LibreOffice's spelling: loext:label-string, no label cell
    # (with its namespace declared, as LibreOffice writes it).
    ods = _rewrite_zip(
        export_ods(_wb())[0], "Object 1/content.xml",
        "<office:document-content ",
        '<office:document-content '
        'xmlns:loext="urn:org:documentfoundation:names:'
        'experimental:office:xmlns:loext:1.0" ')
    ods = _rewrite_zip(
        ods, "Object 1/content.xml",
        'chart:label-cell-address="Data.B5:Data.B5"',
        'loext:label-string="&quot;Sales&quot;"')
    back = import_ods(ods)
    chart = back["sheets"][0]["charts"][0]
    assert chart["name"] == "Sales", chart
    assert chart["range"] == "A5:B7", chart
    assert chart_data(back, 0, chart)["values"] == [10, 20]
