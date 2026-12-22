"""P34-OFFICE: LAMBDA helpers + chart name round-trip.

Phase 33 left MAP/REDUCE/BYROW/BYCOL/SCAN/MAKEARRAY reading
#NAME? and a named chart's name itself not round-tripping
through XLSX/ODS series. This batch evaluates the whole
helper family in both engines (bounded, honest errors) and
re-links an imported chart to the one defined name pointing
at exactly its cells, so the name survives Sangam export,
LibreOffice conversion and re-import. Series that reference
a defined name directly (Excel's ``Book.xlsx!Sales``) also
resolve to their cells.

Ground truth: LibreOffice 24.2.7.2 headless conversions
(docs/planning/phase34/P34-OFFICE.md). LibreOffice cannot
calculate LAMBDA or its helpers yet; the spelling is
preserved and the ODS export note names the limit.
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


def _wb():
    return {"sangam_sheet": 1, "active": 0, "sheets": [
        {"name": "Entry", "cells": {"A1": {"v": "City"}},
         "charts": [{"id": "c1", "kind": "bar", "title": "",
                     "range": "A1:B2", "name": "Sales"}]},
        {"name": "Lists", "cells": {
            "A5": {"v": "Month"}, "B5": {"v": "Sales"},
            "A6": {"v": "Jan"}, "B6": {"v": "10"},
            "A7": {"v": "Feb"}, "B7": {"v": "20"}}}],
        "names": [
            {"name": "Sales", "ref": "Lists!$A$5:$B$7"},
            {"name": "SalesValues", "ref": "Lists!$B$6:$B$7"},
            {"name": "SalesLabels", "ref": "Lists!$A$6:$A$7"},
            {"name": "DoubleIt", "ref": "LAMBDA(x,x*2)"}]}


def _values(formula, names=None, cells=None):
    """One formula at A1 over B1:B3=1,2,3 and C1:C3=10,20,30;
    returns the A1:A4 spill column."""
    from backend.spreadsheet import evaluate_workbook
    data = {"B1": {"v": "1"}, "B2": {"v": "2"}, "B3": {"v": "3"},
            "C1": {"v": "10"}, "C2": {"v": "20"}, "C3": {"v": "30"}}
    data.update(cells or {})
    data["A1"] = {"v": formula}
    wb = {"sangam_sheet": 1, "sheets": [
        {"name": "Data", "cells": data}]}
    if names is not None:
        wb["names"] = names
    values = evaluate_workbook(wb)[0]
    return [values.get(f"A{i}") for i in range(1, 5)]


_NAMES = [
    {"name": "Prices", "ref": "Data!$B$1:$B$3"},
    {"name": "DoubleIt", "ref": "LAMBDA(x,x*2)"},
    {"name": "LocalFn", "ref": "LAMBDA(x,x+100)", "sheet": "Data"},
    {"name": "Fact",
     "ref": "LAMBDA(n,IF(n<=1,1,n*Fact(n-1)))"}]


# ------------------------------------------------------- helpers

def test_map_reduce_scan_byrow_bycol_makearray():
    assert _values("=MAP(B1:B3,LAMBDA(x,x*2))") == [2, 4, 6, None]
    assert _values("=MAP(B1:B3,C1:C3,LAMBDA(a,b,a+b))") == [
        11, 22, 33, None]
    assert _values("=SUM(MAP(B1:B3,LAMBDA(x,x*x)))")[0] == 14
    assert _values("=REDUCE(0,B1:B3,LAMBDA(a,v,a+v))")[0] == 6
    # Row-by-row over a two-column array.
    assert _values("=REDUCE(0,B1:C2,LAMBDA(a,v,a+v))")[0] == 33
    assert _values("=SCAN(0,B1:B3,LAMBDA(a,v,a+v))") == [1, 3, 6, None]
    assert _values("=BYROW(B1:C3,LAMBDA(r,SUM(r)))") == [
        11, 22, 33, None]
    assert _values("=SUM(BYCOL(B1:C3,LAMBDA(c,SUM(c))))")[0] == 66
    assert _values(
        "=INDEX(BYCOL(B1:C3,LAMBDA(c,MAX(c))),1,2)")[0] == 30
    assert _values(
        "=SUM(MAKEARRAY(2,3,LAMBDA(r,c,r*10+c)))")[0] == 102
    assert _values(
        "=INDEX(MAKEARRAY(2,3,LAMBDA(r,c,r*10+c)),2,3)")[0] == 23
    # Text running totals and a scalar array argument.
    assert _values('=REDUCE("",B1:B3,LAMBDA(a,v,a&v))')[0] == "123"
    assert _values("=MAP(5,LAMBDA(x,x*2))")[0] == 10


def test_helpers_take_named_let_and_local_lambdas():
    assert _values("=MAP(B1:B3,DoubleIt)", _NAMES) == [2, 4, 6, None]
    assert _values("=MAP(B1:B2,Data!LocalFn)", _NAMES) == [
        101, 102, None, None]
    assert _values(
        "=LET(f,LAMBDA(x,x+100),MAP(B1:B2,f))") == [101, 102, None, None]
    # A defined name as the array, and as a computed MAP array.
    assert _values("=MAP(Prices,LAMBDA(x,x+1))", _NAMES) == [
        2, 3, 4, None]
    names = [*_NAMES, {"name": "Doubled",
                       "ref": "MAP(Data!$B$1:$B$3,LAMBDA(x,x*2))"},
             {"name": "SumAll",
              "ref": "LAMBDA(xs,REDUCE(0,xs,LAMBDA(a,v,a+v)))"}]
    assert _values("=SUM(Doubled)", names)[0] == 12
    assert _values("=SumAll(B1:B3)", names)[0] == 6
    # Optional parameters read ISOMITTED inside a helper, and
    # helpers nest.
    assert _values(
        "=MAP(B1:B2,LAMBDA(x,[y],x+IF(ISOMITTED(y),10,y)))") == [
        11, 12, None, None]
    assert _values(
        "=MAP(MAP(B1:B2,LAMBDA(x,x*2)),LAMBDA(x,x+1))") == [
        3, 5, None, None]
    # Excel's stored spelling reads the same.
    assert _values(
        "=_xlfn.MAP(B1:B2,_xlfn.LAMBDA(_xlpm.x,_xlpm.x*3))") == [
        3, 6, None, None]


def test_helper_errors_are_honest_and_bounded():
    cases = [
        ("=MAP(B1:B3)", "#VALUE!"),                    # no lambda
        ("=BYROW(B1:C3)", "#VALUE!"),
        ("=REDUCE(0,B1:B3)", "#VALUE!"),
        ("=MAKEARRAY(2,3)", "#VALUE!"),
        ("=MAP(B1:B3,C1:C2,LAMBDA(a,b,a+b))", "#VALUE!"),  # shapes
        ("=MAP(B1:B2,LAMBDA(x,y,x+y))", "#VALUE!"),    # arity
        ("=REDUCE(0,B1:B3,LAMBDA(a,a))", "#VALUE!"),
        ("=MAP(B1:B3,5)", "#CALC!"),                   # not a lambda
        ("=MAP(B1:B3,Nope)", "#NAME?"),                # unknown name
        ("=BYROW(B1:C2,LAMBDA(r,r))", "#CALC!"),       # array result
        ("=MAP(B1:B2,LAMBDA(x,LAMBDA(y,x+y)))", "#CALC!"),
        ("=MAKEARRAY(0,3,LAMBDA(r,c,1))", "#VALUE!"),
        ("=MAKEARRAY(101,100,LAMBDA(r,c,1))", "#VALUE!"),  # cap
        ("=MAP(SEQUENCE(200),LAMBDA(x,Fact(100)))", "#CALC!"),
    ]
    for formula, expected in cases:
        assert _values(formula, _NAMES)[0] == expected, formula
    # An error cell inside the array stops the helper with
    # that error, as SUM over the same range does.
    assert _values("=MAP(B1:B3,LAMBDA(x,x*2))",
                   cells={"B2": {"v": "=1/0"}})[0] == "#DIV/0!"


def test_helper_authoring_and_name_edges():
    from backend.spreadsheet import (
        defined_name_from_spec,
        validation_rule_from_spec,
    )
    # A helper word cannot be a defined name (plain refusal).
    refused = defined_name_from_spec(
        {"name": "MAP", "ref": "B1"}, [], ["Data"])
    assert "formula word" in refused["error"]
    # Checking rules may use helpers with a known lambda name;
    # an unknown lambda name still refuses plainly.
    built = validation_rule_from_spec(
        {"range": "B1:B5", "kind": "custom",
         "value": "=SUM(MAP($B$1:$B$3,DoubleIt))>5"}, _NAMES)
    assert "error" not in built
    unknown = validation_rule_from_spec(
        {"range": "B1:B5", "kind": "custom",
         "value": "=MAP($B$1:$B$3,Nope)>5"}, _NAMES)
    assert 'no name "Nope"' in unknown["error"]
    # A name cycling through a helper reads #CIRC!, never hangs.
    names = [{"name": "Loop",
              "ref": "MAP(Data!$B$1:$B$2,LAMBDA(x,Loop))"}]
    assert _values("=Loop", names)[0] == "#CIRC!"


# ------------------------------------------------- chart name link

def test_chart_name_round_trips_xlsx_and_ods():
    from backend.spreadsheet import (
        chart_data,
        export_ods,
        export_xlsx,
        import_ods,
        import_xlsx,
    )
    wb = _wb()
    for data, importer in [(export_xlsx(wb), import_xlsx),
                           (export_ods(wb)[0], import_ods)]:
        back = importer(data)
        chart = back["sheets"][0]["charts"][0]
        assert chart["name"] == "Sales", chart
        assert chart["range"] == "A5:B7"
        assert chart_data(back, 0, chart)["values"] == [10, 20]
        # The link is live: repointing the name moves the chart.
        for entry in back["names"]:
            if entry["name"] == "Sales":
                entry["ref"] = "Lists!$A$5:$B$6"
        assert chart_data(back, 0, chart)["labels"] == ["Jan"]


def test_chart_name_ambiguous_or_partial_never_guessed():
    from backend.spreadsheet import (
        chart_data,
        export_xlsx,
        import_xlsx,
    )
    # Two names on the same cells: no guess, chart still plots.
    wb = _wb()
    wb["names"].append({"name": "SalesCopy",
                        "ref": "Lists!$A$5:$B$7"})
    back = import_xlsx(export_xlsx(wb))
    chart = back["sheets"][0]["charts"][0]
    assert "name" not in chart
    assert chart_data(back, 0, chart)["values"] == [10, 20]
    # A lambda/constant name never links (it points at no cells).
    wb = _wb()
    wb["names"] = [n for n in wb["names"] if n["name"] != "Sales"]
    wb["sheets"][0]["charts"][0].pop("name")
    wb["sheets"][0]["charts"][0]["range"] = "A5:B7"
    wb["sheets"][0]["charts"][0]["sheet"] = "Lists"
    back = import_xlsx(export_xlsx(wb))
    assert "name" not in back["sheets"][0]["charts"][0]


def test_picked_chart_name_table_wider_than_plot():
    from backend.spreadsheet import (
        chart_data,
        export_ods,
        export_xlsx,
        import_ods,
        import_xlsx,
    )
    # Picked column B of a wider named table: the exported
    # series bound a narrower range, but the name still
    # re-links and the picked plot is unchanged.
    wb = _wb()
    wb["sheets"][1]["cells"].update({
        "C5": {"v": "Costs"}, "C6": {"v": "4"}, "C7": {"v": "5"}})
    wb["names"][0]["ref"] = "Lists!$A$5:$C$7"
    wb["sheets"][0]["charts"][0]["cols"] = [2]
    for data, importer in [(export_xlsx(wb), import_xlsx),
                           (export_ods(wb)[0], import_ods)]:
        back = importer(data)
        chart = back["sheets"][0]["charts"][0]
        assert chart["name"] == "Sales", chart
        assert chart_data(back, 0, chart)["values"] == [10, 20]


def _rewrite_zip(data, member, old, new):
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as source, \
            zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as target:
        for info in source.infolist():
            payload = source.read(info.filename)
            if info.filename == member:
                text = payload.decode()
                assert old in text, (member, text[:400])
                payload = text.replace(old, new).encode()
            target.writestr(info, payload)
    return out.getvalue()


def test_series_referencing_a_name_resolves_to_cells():
    from backend.spreadsheet import (
        chart_data,
        export_ods,
        export_xlsx,
        import_ods,
        import_xlsx,
    )
    wb = _wb()
    # Excel spells a workbook name in a series Book.xlsx!Name.
    xlsx = _rewrite_zip(
        export_xlsx(wb), "xl/charts/chart1.xml",
        "'Lists'!$B$6:$B$7", "Book.xlsx!SalesValues")
    xlsx = _rewrite_zip(
        xlsx, "xl/charts/chart1.xml",
        "'Lists'!$A$6:$A$7", "SalesLabels")
    back = import_xlsx(xlsx)
    chart = back["sheets"][0]["charts"][0]
    assert chart["range"] == "A5:B7", chart
    assert chart["name"] == "Sales", chart
    assert chart_data(back, 0, chart)["values"] == [10, 20]
    # ODS addresses may be the bare name too.
    ods = _rewrite_zip(
        export_ods(wb)[0], "Object 1/content.xml",
        "Lists.B6:Lists.B7", "SalesValues")
    ods = _rewrite_zip(
        ods, "Object 1/content.xml",
        "Lists.A6:Lists.A7", "SalesLabels")
    back = import_ods(ods)
    chart = back["sheets"][0]["charts"][0]
    assert chart["range"] == "A5:B7", chart
    assert chart["name"] == "Sales", chart
    assert chart_data(back, 0, chart)["values"] == [10, 20]


def test_helper_export_spelling_and_ods_note():
    from backend.spreadsheet import (
        evaluate_workbook,
        export_notes,
        export_ods,
        export_xlsx,
        import_ods,
        import_xlsx,
    )
    wb = _wb()
    wb["sheets"][0]["cells"].update({
        "D1": {"v": "=MAP(Lists!B6:B7,LAMBDA(x,x*2))"},
        "D5": {"v": "=REDUCE(0,Lists!B6:B7,LAMBDA(a,v,a+v))"}})
    xlsx = export_xlsx(wb)
    with zipfile.ZipFile(io.BytesIO(xlsx)) as archive:
        sheet_xml = archive.read(
            "xl/worksheets/sheet1.xml").decode()
    assert "_xlfn.MAP(" in sheet_xml
    assert "_xlfn.REDUCE(" in sheet_xml
    back = import_xlsx(xlsx)
    assert evaluate_workbook(back)[0]["D1"] == 20
    assert evaluate_workbook(back)[0]["D5"] == 30
    ods, _note = export_ods(wb)
    with zipfile.ZipFile(io.BytesIO(ods)) as archive:
        content = archive.read("content.xml").decode()
    assert "_xlfn.MAP" in content
    back = import_ods(ods)
    assert evaluate_workbook(back)[0]["D1"] == 20
    notes = export_notes(wb, "ods")
    assert any("MAP" in note and "REDUCE" in note
               for note in notes)


# ------------------------------------------------------- JS mirror

def test_js_mirror_helpers_and_chart_name():
    script = """
import * as C from './mainfiles/frontend/js/features/create/spreadsheet_core.js';
const wb = JSON.parse(process.argv[1]);
const book = C.normalizeWorkbook(wb);
const out = {
  values: C.evaluateWorkbook(book)[0],
  chart: C.chartData(book, 0, book.sheets[0].charts[0]),
  refused: C.buildDefinedName({name: 'MAP', ref: 'Lists!$B$6'},
    [], ['Entry', 'Lists']),
  rule: C.buildValidationRule({range: 'B1:B5', kind: 'custom',
    value: '=SUM(MAP($B$1:$B$3,DoubleIt))>5'}, book.names),
};
console.log(JSON.stringify(out));
"""
    wb = _wb()
    wb["sheets"][0]["cells"].update({
        "D1": {"v": "=MAP(Lists!B6:B7,LAMBDA(x,x*2))"},
        "D4": {"v": "=REDUCE(0,Lists!B6:B7,LAMBDA(a,v,a+v))"},
        "D5": {"v": "=SCAN(0,Lists!B6:B7,LAMBDA(a,v,a+v))"},
        "D8": {"v": "=BYROW(Lists!A6:B7,LAMBDA(r,SUM(r)))"},
        "E1": {"v": "=SUM(BYCOL(Lists!B6:B7,LAMBDA(c,SUM(c))))"},
        "E2": {"v": "=SUM(MAKEARRAY(2,3,LAMBDA(r,c,r*10+c)))"},
        "E3": {"v": "=MAP(Lists!B6:B7,DoubleIt)"},
        "E6": {"v": "=MAP(Lists!B6:B7,5)"},
        "E7": {"v": "=MAP(Lists!B6:B7,Nope)"},
        "E8": {"v": "=MAKEARRAY(0,3,LAMBDA(r,c,1))"}})
    result = subprocess.run(
        ["node", "--input-type=module", "-e", script,
         json.dumps(wb)],
        check=False, cwd=_ROOT, capture_output=True, text=True,
        timeout=60)
    assert result.returncode == 0, result.stderr
    out = json.loads(result.stdout)
    values = out["values"]
    assert [values["D1"], values["D2"]] == [20, 40]
    assert values["D4"] == 30
    assert [values["D5"], values["D6"]] == [10, 30]
    assert [values["D8"], values["D9"]] == [10, 20]
    assert values["E1"] == 30
    assert values["E2"] == 102
    assert [values["E3"], values["E4"]] == [20, 40]
    assert values["E6"] == "#CALC!"
    assert values["E7"] == "#NAME?"
    assert values["E8"] == "#VALUE!"
    assert out["chart"]["name"] == "Sales"
    assert out["chart"]["values"] == [10, 20]
    assert "formula word" in out["refused"]["error"]
    assert "error" not in out["rule"]
