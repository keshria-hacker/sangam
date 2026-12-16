"""P30-OFFICE: daily-driver formula parity (no-AI first).

Probing found the engine knew only ~40 functions: COUNTIF/SUMIF,
VLOOKUP/INDEX/MATCH/XLOOKUP, MEDIAN, TEXTJOIN and friends all
showed #NAME?, so an ordinary Excel/LibreOffice sheet imported
with dead totals and lookups, and highlight/checking rules using
them were refused as unknown. ROUND used banker's rounding
(2.5 -> 2, Excel/LibreOffice give 3), SEARCH had no wildcards
(the P27 leftover), DATE/TIME refused overflow instead of
rolling like Excel, and newer functions (XLOOKUP/TEXTJOIN/
CONCAT/MAXIFS) were written to XLSX without Excel's ``_xlfn.``
prefix and read back from Excel/ODS spellings as #NAME?.

Ground truth: LibreOffice 24.2.7.2 headless recalculation of the
same formulas (see docs/planning/phase30/P30-OFFICE.md).
"""
from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import zipfile
from datetime import date
from pathlib import Path

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _wb(formulas, cells=None):
    merged = {
        "A1": {"v": "apple"}, "A2": {"v": "Banana"},
        "A3": {"v": "10"}, "A4": {"v": "20"},
        "B1": {"v": "5"}, "B2": {"v": "7"},
        "B3": {"v": "100"}, "B4": {"v": "200"},
        "C1": {"v": "2024-01-15"}, "C2": {"v": "2024-02-20"},
    }
    merged.update(cells or {})
    for i, formula in enumerate(formulas, 1):
        merged[f"Z{i}"] = {"v": formula}
    return {"sangam_sheet": 1, "active": 0,
            "sheets": [{"name": "Data", "cells": merged}]}


def _values(formulas, cells=None):
    from backend.spreadsheet import evaluate_workbook
    got = evaluate_workbook(_wb(formulas, cells))[0]
    return [got[f"Z{i}"] for i in range(1, len(formulas) + 1)]


def test_criteria_family_counts_and_sums_like_excel():
    formulas = [
        '=COUNTIF(A3:A4,">15")', '=COUNTIF(A1:A2,"a*")',
        '=COUNTIF(A1:A4,"<>apple")', '=COUNTIF(A1:B4,"")',
        '=COUNTIF(B1:B4,">=100")', '=COUNTIF(A1:A2,"BANANA")',
        '=COUNTIF(A3:A4,10)', '=COUNTIFS(A3:A4,">5",B3:B4,"<150")',
        '=SUMIF(A1:A2,"a*",B1:B2)', '=SUMIF(B1:B4,">=100")',
        '=SUMIFS(B3:B4,A3:A4,">5")', '=AVERAGEIF(B1:B4,">50")',
        '=AVERAGEIFS(B3:B4,A3:A4,">15")',
        '=MAXIFS(B3:B4,A3:A4,">5")', '=MINIFS(B3:B4,A3:A4,">5")',
        '=COUNTIF(C1:C2,">=2024-02-01")',
        '=SUMIF(A3:A4,">15",B3:B4)',
        # Mismatched criteria ranges are an honest error, and an
        # average of nothing is #DIV/0! (Excel), max of nothing 0.
        '=SUMIFS(B1:B4,A3:A4,">5")', '=AVERAGEIF(B1:B4,">999")',
        '=MAXIFS(B1:B4,B1:B4,">999")',
        '=COUNTIF(A1:A2,"b?nana")', '=COUNTIF(A1:A2,"~*")',
    ]
    assert _values(formulas) == [
        1, 1, 3, 0, 2, 1, 1, 1, 5, 300, 300, 150, 200, 200,
        100, 1, 200, "#VALUE!", "#DIV/0!", 0, 1, 0]


def test_lookup_family_exact_approx_and_not_found():
    formulas = [
        '=VLOOKUP("banana",A1:B2,2,FALSE)',
        '=VLOOKUP(15,A3:B4,2,TRUE)', '=VLOOKUP(15,A3:B4,2)',
        '=VLOOKUP("zzz",A1:B2,2,FALSE)',
        '=HLOOKUP(5,B1:B2,2,FALSE)',
        '=INDEX(B1:B4,2)', '=INDEX(A1:B2,2,2)',
        '=INDEX(A1:B1,2)', '=INDEX(B1:B4,9)',
        '=MATCH("Banana",A1:A2,0)', '=MATCH("b*",A1:A2,0)',
        '=MATCH(15,B1:B4,1)', '=MATCH(15,B1:B4,-1)',
        '=MATCH("zzz",A1:A2,0)',
        '=XLOOKUP("Banana",A1:A2,B1:B2)',
        '=XLOOKUP("zzz",A1:A2,B1:B2,"none")',
        '=XLOOKUP(15,A3:A4,B3:B4,"none",-1)',
        '=XLOOKUP(15,A3:A4,B3:B4,"none",1)',
        '=XLOOKUP("b*",A1:A2,B1:B2,"none",2)',
        '=IFNA(VLOOKUP("zzz",A1:B2,2,FALSE),"none")',
        '=IFNA(1/0,"none")', '=ISNA(MATCH("zzz",A1:A2,0))',
        '=SUM(INDEX(B1:B4,0))',
    ]
    assert _values(formulas) == [
        7, 100, 100, "#N/A", 7, 7, 7, 5, "#REF!", 2, 2, 2,
        "#N/A", "#N/A", 7, "none", 100, 200, 7, "none",
        "#DIV/0!", True, 312]


def test_stats_text_and_date_functions():
    formulas = [
        '=MEDIAN(B1:B4)', '=MEDIAN(B1:B3)', '=LARGE(B1:B4,2)',
        '=SMALL(B1:B4,2)', '=LARGE(B1:B4,9)',
        '=COUNTBLANK(A1:C4)', '=SUMPRODUCT(A3:A4,B3:B4)',
        '=TEXTJOIN(", ",TRUE,A1:A2)',
        '=TEXTJOIN("-",FALSE,A1,"",A2)',
        '=SUBSTITUTE("aaa","a","b",2)',
        '=SUBSTITUTE("aaa","a","b")', '=REPT("ab",3)',
        '=EXACT("a","A")', '=EXACT("a","a")',
        '=PROPER("hello world")', '=VALUE("42.5")',
        '=VALUE("10%")', '=EOMONTH(DATE(2024,1,15),1)',
        '=EDATE(DATE(2024,1,31),1)', '=WEEKDAY(DATE(2024,1,1))',
        '=WEEKDAY(DATE(2024,1,1),2)', '=DATEVALUE("2024-02-03")',
        '=REPT("x",-1)', '=VALUE("words")',
    ]
    assert _values(formulas) == [
        53.5, 7, 100, 7, "#NUM!", 2, 5000, "apple, Banana",
        "apple--Banana", "aba", "bbb", "ababab", False, True,
        "Hello World", 42.5, 0.1, date(2024, 2, 29),
        date(2024, 2, 29), 2, 1, date(2024, 2, 3),
        "#VALUE!", "#VALUE!"]


def test_round_search_date_time_match_excel():
    formulas = [
        '=ROUND(2.5)', '=ROUND(-2.5)', '=ROUND(2.675,2)',
        '=ROUND(1234.567,-2)', '=SEARCH("a*e","apple")',
        '=SEARCH("a?ple","apple")', '=SEARCH("~*","a*b")',
        '=SEARCH("PLE","apple")', '=SEARCH("z","apple")',
        '=DATE(2024,13,1)', '=DATE(2024,1,32)',
        '=DATE(2024,0,15)', '=TIME(25,70,0)', '=SQRT(-1)',
        '=FIND("","abc")', '=SEARCH("","abc",5)',
    ]
    got = _values(formulas)
    assert got[:9] == [3, -3, 2.68, 1200, 1, 1, 2, 3, "#VALUE!"]
    assert got[9:12] == [date(2025, 1, 1), date(2024, 2, 1),
                          date(2023, 12, 15)]
    assert abs(got[12] - (2 * 3600 + 10 * 60) / 86400) < 1e-12
    assert got[13:] == ["#NUM!", 1, "#VALUE!"]


def test_rules_may_use_the_new_functions():
    from backend.spreadsheet import conditional_rule_from_spec
    ok = conditional_rule_from_spec({
        "range": "B1:B4", "kind": "formula",
        "value": '=VLOOKUP($A1,$A$1:$B$4,2,FALSE)>50',
        "fill": "#ffc7ce"})
    assert "error" not in ok, ok
    bad = conditional_rule_from_spec({
        "range": "B1:B4", "kind": "formula",
        "value": '=WEBSERVICE("https://example.com")="x"', "fill": "#ffc7ce"})
    assert "WEBSERVICE" in bad.get("error", ""), bad


def test_xlsx_spelling_prefixes_newer_functions_both_ways():
    from backend.spreadsheet import evaluate_workbook, export_xlsx, import_xlsx
    wb = _wb(['=XLOOKUP("Banana",A1:A2,B1:B2)',
              '=TEXTJOIN(", ",TRUE,A1:A2)',
              '=CONCAT(A1,A2)', '=MAXIFS(B3:B4,A3:A4,">5")',
              '=COUNTIF(A3:A4,">15")'])
    data = export_xlsx(wb)
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        sheet_xml = archive.read(
            "xl/worksheets/sheet1.xml").decode()
    # Excel stores post-2007 functions with the _xlfn. prefix;
    # writing them bare makes Excel repair / #NAME? the file.
    for needle in ("_xlfn.XLOOKUP", "_xlfn.TEXTJOIN",
                   "_xlfn.CONCAT", "_xlfn.MAXIFS"):  # IFNA below
        assert needle in sheet_xml, needle
    assert "COUNTIF" in sheet_xml and "_xlfn.COUNTIF" not in sheet_xml
    back = import_xlsx(data)
    values = evaluate_workbook(back)[0]
    assert [values[f"Z{i}"] for i in range(1, 6)] == [
        7, "apple, Banana", "appleBanana", 200, 1]
    # A file Excel itself wrote carries the prefix in the stored
    # formula; Sangam must still evaluate it, not show #NAME?.
    ifna = export_xlsx(_wb(
        ['=IFNA(VLOOKUP("z",A1:B2,2,FALSE),"none")']))
    with zipfile.ZipFile(io.BytesIO(ifna)) as archive:
        assert "_xlfn.IFNA" in archive.read(
            "xl/worksheets/sheet1.xml").decode()
    excel = _wb(['=_xlfn.XLOOKUP("Banana",A1:A2,B1:B2)',
                 '=_xlfn.TEXTJOIN(", ",TRUE,A1:A2)'])
    assert evaluate_workbook(excel)[0]["Z1"] == 7
    assert evaluate_workbook(excel)[0]["Z2"] == "apple, Banana"


def test_ods_spelling_round_trips_and_notes_xlookup():
    from backend.spreadsheet import evaluate_workbook, export_notes, export_ods, import_ods
    wb = _wb(['=TEXTJOIN(", ",TRUE,A1:A2)',
              '=COUNTIF(A3:A4,">15")',
              '=VLOOKUP("banana",A1:B2,2,FALSE)',
              '=XLOOKUP("Banana",A1:A2,B1:B2)'])
    data, _ = export_ods(wb)
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        content = archive.read("content.xml").decode()
    # LibreOffice's ODS spelling for TEXTJOIN (verified by a real
    # conversion); the rest share Excel's names.
    assert "COM.MICROSOFT.TEXTJOIN" in content
    back = import_ods(data)
    values = evaluate_workbook(back)[0]
    assert [values[f"Z{i}"] for i in range(1, 5)] == [
        "apple, Banana", 1, 7, 7]
    # LibreOffice 24.2 cannot calculate XLOOKUP from ODS, so the
    # export names that instead of dropping it silently.
    notes = export_notes(wb, "ods")
    assert any("XLOOKUP" in note for note in notes), notes


def test_js_mirror_agrees_on_the_new_formulas():
    formulas = [
        '=COUNTIF(A3:A4,">15")', '=SUMIFS(B3:B4,A3:A4,">5")',
        '=VLOOKUP("banana",A1:B2,2,FALSE)',
        '=XLOOKUP("zzz",A1:A2,B1:B2,"none")',
        '=INDEX(A1:B2,2,2)', '=MATCH("b*",A1:A2,0)',
        '=MEDIAN(B1:B4)', '=TEXTJOIN(", ",TRUE,A1:A2)',
        '=ROUND(2.675,2)', '=ROUND(-2.5)',
        '=SEARCH("a*e","apple")', '=DATE(2024,13,1)',
        '=EOMONTH(DATE(2024,1,15),1)', '=SQRT(-1)',
        '=IFNA(VLOOKUP("zzz",A1:B2,2,FALSE),"none")',
        '=_xlfn.XLOOKUP("Banana",A1:A2,B1:B2)',
    ]
    script = """
import { evaluateWorkbook }
  from './mainfiles/frontend/js/features/create/spreadsheet_core.js';
const wb = JSON.parse(process.argv[1]);
const values = evaluateWorkbook(wb)[0];
const out = {};
for (const [ref, value] of Object.entries(values)) {
  out[ref] = value instanceof Date
    ? value.toISOString().slice(0, 10) : value;
}
console.log(JSON.stringify(out));
"""
    out = subprocess.run(
        ["node", "--input-type=module", "-e", script,
         json.dumps(_wb(formulas))],
        cwd=_ROOT, check=False, capture_output=True, text=True,
        timeout=60)
    assert out.returncode == 0, out.stderr
    got = json.loads(out.stdout)
    expected = _values(formulas)
    for i, want in enumerate(expected, 1):
        have = got[f"Z{i}"]
        expected_text = want.isoformat() \
            if isinstance(want, date) else want
        assert have == expected_text, (formulas[i - 1], have, want)
