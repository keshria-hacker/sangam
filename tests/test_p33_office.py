"""P33-OFFICE: name manager, name-fed lists/charts, LAMBDA.

Phase 32 left defined names un-authorable in the grid, unusable
as a checking-rule list source or chart source, and LAMBDA
reading #NAME?. This batch closes all three: authoring APIs
behind a plain-words Named ranges panel, validation
``source: "name"`` and chart ``"name"`` resolved live, and
bounded LAMBDA evaluation (depth/call caps read #CALC!, never
hang).

Ground truth: LibreOffice 24.2.7.2 headless conversions
(docs/planning/phase33/P33-OFFICE.md). LibreOffice carries a
name-fed validation list in both XLSX and ODS; it cannot
calculate LAMBDA yet (Err:509), so LAMBDA follows Excel
semantics and the ODS export names the limit.
"""
from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _wb():
    return {"sangam_sheet": 1, "active": 0, "sheets": [
        {"name": "Entry", "cells": {"A1": {"v": "City"}},
         "validations": [{"range": "B1:B5", "kind": "list",
                          "source": "name", "values": ["Cities"]}],
         "charts": [{"id": "c1", "kind": "bar", "title": "",
                     "range": "A1:B2", "name": "Sales"}]},
        {"name": "Lists", "cells": {
            "A1": {"v": "Delhi"}, "A2": {"v": "Goa"},
            "A3": {"v": "Pune"}, "A5": {"v": "Month"},
            "B5": {"v": "Sales"}, "A6": {"v": "Jan"},
            "B6": {"v": "10"}, "A7": {"v": "Feb"},
            "B7": {"v": "20"}}}],
        "names": [
            {"name": "Cities", "ref": "Lists!$A$1:$A$3"},
            {"name": "Sales", "ref": "Lists!$A$5:$B$7"},
            {"name": "DoubleIt", "ref": "LAMBDA(x,x*2)"},
            {"name": "Fact",
             "ref": "LAMBDA(n,IF(n<=1,1,n*Fact(n-1)))"}]}


def _formula_values(formulas, names=None):
    from backend.spreadsheet import evaluate_workbook
    cells = {f"A{i}": {"v": formula}
             for i, formula in enumerate(formulas, 1)}
    wb = {"sangam_sheet": 1, "sheets": [
        {"name": "Data", "cells": cells},
        {"name": "Other", "cells": {"A1": {"v": "42"}}}]}
    if names is not None:
        wb["names"] = names
    values = evaluate_workbook(wb)[0]
    return [values.get(f"A{i}") for i in range(1, len(formulas) + 1)]


# ---------------------------------------------------------- LAMBDA

def test_lambda_immediate_named_and_let_calls():
    names = [{"name": "DoubleIt", "ref": "LAMBDA(x,x*2)"},
             {"name": "Fact",
              "ref": "LAMBDA(n,IF(n<=1,1,n*Fact(n-1)))"},
             {"name": "LocalFn", "ref": "LAMBDA(x,x+100)",
              "sheet": "Data"}]
    assert _formula_values([
        "=LAMBDA(x,x*2)(21)", "=DoubleIt(21)", "=Fact(5)",
        "=LET(f,LAMBDA(x,x+1),f(4))",
        "=LET(x,10,LAMBDA(y,x+y))(5)",
        "=LAMBDA(x,[y],x+IF(ISOMITTED(y),2,y))(1)",
        "=LAMBDA(x,[y],x+IF(ISOMITTED(y),2,y))(1,6)",
        "=LocalFn(1)", "=Data!LocalFn(1)",
        "=_xlfn.LAMBDA(_xlpm.x,_xlpm.x*3)(2)",
    ], names) == [42, 42, 120, 5, 15, 3, 7, 101, 101, 6]


def test_lambda_errors_are_honest_and_bounded():
    names = [{"name": "DoubleIt", "ref": "LAMBDA(x,x*2)"},
             {"name": "Fact",
              "ref": "LAMBDA(n,IF(n<=1,1,n*Fact(n-1)))"},
             {"name": "TaxRate", "ref": "0.18"}]
    assert _formula_values([
        "=LAMBDA(x,x*2)",          # uncalled, as Excel
        "=DoubleIt()",             # too few
        "=DoubleIt(1,2)",          # too many
        "=Nope(1)",                # unknown
        "=TaxRate(1)",             # not a function
        "=LAMBDA(x,x,x)(1,2)",     # duplicate parameter
        "=LAMBDA([x],y,x+y)(1,2)",  # required after optional
        "=Fact(100)",              # depth cap, never a hang
        "=LAMBDA(x,x)(1,2)",
    ], names) == ["#CALC!", "#VALUE!", "#VALUE!", "#NAME?",
                  "#NAME?", "#VALUE!", "#VALUE!", "#CALC!",
                  "#VALUE!"]


def test_lambda_returning_array_spills():
    from backend.spreadsheet import evaluate_workbook, spill_overlay
    wb = {"sangam_sheet": 1, "sheets": [{"name": "Data", "cells": {
        "B1": {"v": "30"}, "B2": {"v": "10"}, "B3": {"v": "20"},
        "A1": {"v": "=SortedPrices()"}, "A5": {"v": "=DoubleIt(B1:B3)"}}}],
        "names": [
            {"name": "SortedPrices",
             "ref": "LAMBDA(SORT(Data!$B$1:$B$3))"},
            {"name": "DoubleIt", "ref": "LAMBDA(x,x*2)"}]}
    values = evaluate_workbook(wb)[0]
    assert [values["A1"], values["A2"], values["A3"]] == [10, 20, 30]
    assert [values["A5"], values["A6"], values["A7"]] == [60, 20, 40]
    overlay = spill_overlay(wb)[0]
    assert overlay["A2"] == "A1" and overlay["A6"] == "A5"


def test_authored_rule_may_call_named_lambda():
    from backend.spreadsheet import validation_rule_from_spec
    spec = {"range": "B1:B5", "kind": "custom",
            "value": "=DoubleIt(B1)>10"}
    built = validation_rule_from_spec(
        spec, [{"name": "DoubleIt", "ref": "LAMBDA(x,x*2)"}])
    assert "error" not in built
    assert "error" in validation_rule_from_spec(spec, [])
    lambda_spec = {"range": "B1:B5", "kind": "custom",
                   "value": "=LAMBDA(x,[y],x+IF(ISOMITTED(y),1,y))(B1)>2"}
    assert "error" not in validation_rule_from_spec(lambda_spec, [])


# ------------------------------------------------- name authoring

def test_name_authoring_plain_refusals_and_scopes():
    from backend.spreadsheet import defined_name_from_spec
    sheets = ["Data", "Lists"]
    built = defined_name_from_spec(
        {"name": "TaxRate", "ref": "=Lists!$B$1", "scope": ""},
        [], sheets)
    assert built == {"entry": {"name": "TaxRate",
                               "ref": "Lists!$B$1"}}
    local = defined_name_from_spec(
        {"name": "TaxRate", "ref": "$B$2", "scope": "data",
         "hidden": True}, [built["entry"]], sheets)
    assert local["entry"] == {"name": "TaxRate", "ref": "$B$2",
                              "sheet": "Data", "hidden": True}
    for spec, words in [
            ({"name": "", "ref": "A1"}, "Type a name"),
            ({"name": "A1", "ref": "B1"}, "cell address"),
            ({"name": "SUM", "ref": "B1"}, "formula word"),
            ({"name": "my rate", "ref": "B1"}, "no spaces"),
            ({"name": "MyRate", "ref": ""}, "refers to"),
            ({"name": "MyRate", "ref": "Lists!"}, "could not be read"),
            ({"name": "MyRate", "ref": "B1", "scope": "Nope"},
             "no sheet called")]:
        result = defined_name_from_spec(spec, [], sheets)
        assert words in result["error"], (spec, result)
    duplicate = defined_name_from_spec(
        {"name": "taxrate", "ref": "B9"}, [built["entry"]], sheets)
    assert "already a name" in duplicate["error"]
    editing = defined_name_from_spec(
        {"name": "TaxRate", "ref": "B9"}, [built["entry"]], sheets,
        editing_index=0)
    assert "entry" in editing


def test_upsert_and_delete_defined_name():
    from backend.spreadsheet import (
        SpreadsheetError,
        defined_name_description,
        delete_defined_name,
        evaluate_workbook,
        upsert_defined_name,
    )
    wb = _wb()
    wb = upsert_defined_name(
        wb, {"name": "TaxRate", "ref": "0.18"})
    assert defined_name_description(wb["names"][-1]) == (
        "TaxRate — whole workbook — refers to 0.18")
    wb = upsert_defined_name(
        wb, {"name": "TaxRate", "ref": "0.2"},
        index=len(wb["names"]) - 1)
    wb["sheets"][0]["cells"]["C1"] = {"v": "=100*TaxRate"}
    assert evaluate_workbook(wb)[0]["C1"] == 20
    with pytest.raises(SpreadsheetError):
        upsert_defined_name(wb, {"name": "Cities", "ref": "A1"})
    wb = delete_defined_name(wb, len(wb["names"]) - 1)
    assert "TaxRate" not in {n["name"] for n in wb["names"]}
    with pytest.raises(SpreadsheetError):
        delete_defined_name(wb, 99)


# ------------------------------------------- name-fed list source

def test_validation_list_from_named_range_reads_live():
    from backend.spreadsheet import delete_defined_name, validation_check, validation_description
    wb = _wb()
    rule = wb["sheets"][0]["validations"][0]
    assert validation_description(rule) == (
        "one of the values in the named range Cities")
    assert validation_check(wb["sheets"][0], "B2", "Goa", wb) is None
    assert validation_check(wb["sheets"][0], "B2", "Paris", wb) == (
        "B2 must be one of the values in the named range Cities.")
    # Editing the named cells changes the list; so does
    # repointing the name; deleting it never blocks on a guess.
    wb["sheets"][1]["cells"]["A2"] = {"v": "Jaipur"}
    assert validation_check(wb["sheets"][0], "B2", "Goa", wb)
    assert validation_check(wb["sheets"][0], "B2", "Jaipur", wb) is None
    wb["names"][0]["ref"] = "Lists!$A$1:$A$2"
    assert validation_check(wb["sheets"][0], "B2", "Pune", wb)
    wb = delete_defined_name(wb, 0)
    assert validation_check(wb["sheets"][0], "B2", "Anything", wb) is None


def test_validation_list_from_computed_and_local_names():
    from backend.spreadsheet import validation_check
    wb = _wb()
    wb["names"].append(
        {"name": "SortedCities", "ref": "SORT(Lists!$A$1:$A$3)"})
    wb["names"].append(
        {"name": "LocalCities", "ref": "Lists!$A$1:$A$2",
         "sheet": "Entry"})
    wb["sheets"][0]["validations"] = [
        {"range": "B1:B5", "kind": "list", "source": "name",
         "values": ["SortedCities"]},
        {"range": "C1:C5", "kind": "list", "source": "name",
         "values": ["Entry!LocalCities"]}]
    assert validation_check(wb["sheets"][0], "B2", "Goa", wb) is None
    assert validation_check(wb["sheets"][0], "B2", "Paris", wb)
    assert validation_check(wb["sheets"][0], "C2", "Pune", wb)
    assert validation_check(wb["sheets"][0], "C2", "Delhi", wb) is None
    # A lambda name as a list source yields no options and
    # never blocks.
    wb["sheets"][0]["validations"][0]["values"] = ["DoubleIt"]
    assert validation_check(wb["sheets"][0], "B2", "Anything", wb) is None


def test_validation_builder_accepts_known_name_only():
    from backend.spreadsheet import validation_rule_from_spec
    wb = _wb()
    spec = {"range": "B1:B5", "kind": "list", "sourceRange": "Cities"}
    built = validation_rule_from_spec(spec, wb["names"])
    assert built["rule"]["source"] == "name"
    assert built["rule"]["values"] == ["Cities"]
    unknown = validation_rule_from_spec(
        {**spec, "sourceRange": "Nope"}, wb["names"])
    assert 'no named range "Nope" yet' in unknown["error"]
    # Without the workbook's names the old refusal stands.
    assert "error" in validation_rule_from_spec(spec)


# ------------------------------------------------- name-fed chart

def test_chart_from_named_range_follows_the_name():
    from backend.spreadsheet import chart_data, delete_defined_name
    wb = _wb()
    data = chart_data(wb, 0, wb["sheets"][0]["charts"][0])
    assert data["range"] == "A5:B7"
    assert data["labels"] == ["Jan", "Feb"]
    assert data["values"] == [10, 20]
    assert data["name"] == "Sales"
    assert data["source_sheet"] == "Lists"
    wb["names"][1]["ref"] = "Lists!$A$5:$B$6"
    assert chart_data(wb, 0, wb["sheets"][0]["charts"][0])["labels"] == ["Jan"]
    # Deleted name: the chart keeps drawing its last cells.
    wb = delete_defined_name(wb, 1)
    data = chart_data(wb, 0, wb["sheets"][0]["charts"][0])
    assert data["range"] == "A1:B2"


def test_name_fed_list_and_chart_round_trip_xlsx_ods():
    from backend.spreadsheet import (
        chart_data,
        export_notes,
        export_ods,
        export_xlsx,
        import_ods,
        import_xlsx,
    )
    wb = _wb()
    wb["sheets"][0]["cells"]["D1"] = {"v": "=DoubleIt(21)"}
    xlsx = export_xlsx(wb)
    with zipfile.ZipFile(io.BytesIO(xlsx)) as archive:
        sheet_xml = archive.read("xl/worksheets/sheet1.xml").decode()
    assert "<formula1>Cities</formula1>" in sheet_xml
    back = import_xlsx(xlsx)
    rule = back["sheets"][0]["validations"][0]
    assert rule["source"] == "name" and rule["values"] == ["Cities"]
    chart = back["sheets"][0]["charts"][0]
    assert chart["range"] == "A5:B7"  # resolved cells travel
    assert chart_data(back, 0, chart)["values"] == [10, 20]

    ods, _note = export_ods(wb)
    with zipfile.ZipFile(io.BytesIO(ods)) as archive:
        content = archive.read("content.xml").decode()
    assert "cell-content-is-in-list(Cities)" in content
    back = import_ods(ods)
    rule = back["sheets"][0]["validations"][0]
    assert rule["source"] == "name" and rule["values"] == ["Cities"]
    chart = back["sheets"][0]["charts"][0]
    assert chart_data(back, 0, chart)["values"] == [10, 20]
    notes = export_notes(wb, "ods")
    assert any("LAMBDA" in note for note in notes)


def test_sheet_local_name_list_round_trip():
    from backend.spreadsheet import export_ods, export_xlsx, import_ods, import_xlsx
    wb = _wb()
    wb["names"].append({"name": "LocalCities",
                        "ref": "Lists!$A$1:$A$2", "sheet": "Entry"})
    wb["sheets"][0]["validations"][0]["values"] = ["Entry!LocalCities"]
    for data, importer in [(export_xlsx(wb), import_xlsx),
                           (export_ods(wb)[0], import_ods)]:
        back = importer(data)
        rule = back["sheets"][0]["validations"][0]
        assert rule["source"] == "name", rule
        assert rule["values"] == ["Entry!LocalCities"], rule


# ------------------------------------------------------- JS mirror

def test_js_mirror_lambda_lists_charts_and_authoring():
    script = """
import * as C from './mainfiles/frontend/js/features/create/spreadsheet_core.js';
const wb = JSON.parse(process.argv[1]);
const book = C.normalizeWorkbook(wb);
const out = {
  values: C.evaluateWorkbook(book)[0],
  options: C.listOptions(book.sheets[0],
    book.sheets[0].validations[0], book),
  check: C.validationCheck(book.sheets[0], 'B2', 'Paris', book),
  chart: C.chartData(book, 0, book.sheets[0].charts[0]),
  built: C.buildDefinedName({name: 'TaxRate', ref: 'Lists!$B$6'},
    book.names, ['Entry', 'Lists']),
  refused: C.buildDefinedName({name: 'A1', ref: 'Lists!$B$6'},
    [], ['Entry']),
  rule: C.buildValidationRule({range: 'B1:B5', kind: 'list',
    sourceRange: 'Cities'}, book.names),
  unknown: C.buildValidationRule({range: 'B1:B5', kind: 'list',
    sourceRange: 'Nope'}, book.names),
  spec: C.validationRuleSpec(book.sheets[0].validations[0]),
  resolved: C.resolveDefinedNameRange(book, 0, 'Sales'),
};
console.log(JSON.stringify(out));
"""
    wb = _wb()
    wb["sheets"][0]["cells"].update({
        "D1": {"v": "=DoubleIt(21)"}, "D2": {"v": "=Fact(5)"},
        "D3": {"v": "=LAMBDA(x,[y],x+IF(ISOMITTED(y),2,y))(1)"},
        "D4": {"v": "=LAMBDA(x,x*2)"}})
    result = subprocess.run(
        ["node", "--input-type=module", "-e", script,
         json.dumps(wb)],
        check=False, cwd=_ROOT, capture_output=True, text=True,
        timeout=60)
    assert result.returncode == 0, result.stderr
    out = json.loads(result.stdout)
    assert [out["values"][f"D{i}"] for i in range(1, 5)] == [
        42, 120, 3, "#CALC!"]
    assert out["options"] == ["Delhi", "Goa", "Pune"]
    assert out["check"] == (
        "B2 must be one of the values in the named range Cities.")
    assert out["chart"]["range"] == "A5:B7"
    assert out["chart"]["values"] == [10, 20]
    assert out["chart"]["source_sheet"] == "Lists"
    assert out["built"] == {"entry": {"name": "TaxRate",
                                      "ref": "Lists!$B$6"}}
    assert "cell address" in out["refused"]["error"]
    assert out["rule"]["rule"]["source"] == "name"
    assert 'no named range "Nope" yet' in out["unknown"]["error"]
    assert out["spec"]["sourceRange"] == "Cities"
    assert out["resolved"] == {"sheetIdx": 1, "sheet": "Lists",
                               "range": "A5:B7"}
