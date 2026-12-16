"""P31-OFFICE: the recorded unknown-by-name formula leftovers.

P30 closed the daily-driver families and honestly left OFFSET /
INDIRECT / TEXT / IFS / SWITCH / spill-array / financial functions
unknown by name: an ordinary loan sheet (PMT), a report sheet
(TEXT, IFS) or a dynamic-range sheet (OFFSET, INDIRECT, SORT)
imported with #NAME? cells and rules using them were refused.

Ground truth: LibreOffice 24.2.7.2 headless recalculation of the
same formulas (docs/planning/phase31/P31-OFFICE.md). LibreOffice
cannot calculate the dynamic-array family (SORT/UNIQUE/FILTER/
SEQUENCE) yet; those follow Excel semantics and the ODS export
names the limit instead of dropping them silently. INDIRECT to
another file is refused (#REF!) — Sangam never opens external
workbooks from a formula.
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


def _wb(formulas, cells=None):
    merged = {
        "A1": {"v": "apple"}, "A2": {"v": "Banana"},
        "A3": {"v": "10"}, "A4": {"v": "20"},
        "B1": {"v": "5"}, "B2": {"v": "7"},
        "B3": {"v": "100"}, "B4": {"v": "200"},
        "C1": {"v": "2024-01-15"}, "C2": {"v": "2024-02-20"},
        "D1": {"v": "-100"}, "D2": {"v": "50"}, "D3": {"v": "60"},
        "E1": {"v": "7"}, "E2": {"v": "7"}, "E3": {"v": "9"},
        "F1": {"v": "2024-01-01"}, "F2": {"v": "2024-07-01"},
        "F3": {"v": "2025-01-01"},
        "G1": {"v": "-1000"}, "G2": {"v": "600"},
        "G3": {"v": "600"},
    }
    merged.update(cells or {})
    for i, formula in enumerate(formulas, 1):
        merged[f"Z{i}"] = {"v": formula}
    return {"sangam_sheet": 1, "active": 0, "sheets": [
        {"name": "Data", "cells": merged},
        {"name": "Other", "cells": {"A1": {"v": "42"},
                                    "B2": {"v": "9"}}}]}


def _values(formulas, cells=None):
    from backend.spreadsheet import evaluate_workbook
    got = evaluate_workbook(_wb(formulas, cells))[0]
    return [got[f"Z{i}"] for i in range(1, len(formulas) + 1)]


def test_ifs_switch_choose_are_lazy_like_excel():
    formulas = [
        '=IFS(FALSE,"a",TRUE,"b")', '=IFS(FALSE,"a")',
        '=IFS(TRUE,1,TRUE,1/0)', '=IFS(TRUE)',
        '=SWITCH(2,1,"one",2,"two","other")',
        '=SWITCH(9,1,"one","other")', '=SWITCH(9,1,"one")',
        '=SWITCH("BANANA","apple",1,"banana",2)',
        '=SWITCH(1,1,"a",1/0)',
        '=CHOOSE(2,"a","b")', '=CHOOSE(1,"a",1/0)',
        '=CHOOSE(9,"a")', '=CHOOSE(0,"a")',
        '=SUM(CHOOSE(1,B3:B4,B1:B2))',
    ]
    assert _values(formulas) == [
        "b", "#N/A", 1, "#VALUE!", "two", "other", "#N/A", 2,
        "a", "b", "a", "#VALUE!", "#VALUE!", 300]


def test_offset_indirect_address_stay_inside_the_workbook():
    formulas = [
        '=OFFSET(A3,1,0)', '=SUM(OFFSET(A3,0,0,2,1))',
        '=SUM(OFFSET(B1,2,0,2))', '=SUM(OFFSET(A3:B4,1,0))',
        '=OFFSET(A1,-1,0)', '=OFFSET(A3,0,0,0,1)',
        '=OFFSET(A3,0,500)', '=SUM(OFFSET(A1,0,0,5000,200))',
        '=INDEX(OFFSET(A1:B2,2,0),2,2)',
        '=INDIRECT("B3")', '=INDIRECT("Other!A1")',
        '=INDIRECT("\'Other\'!B2")', '=SUM(INDIRECT("B3:B4"))',
        '=INDIRECT("R3C2",FALSE)', '=INDIRECT("ZZZ99999")',
        '=INDIRECT("NoSheet!A1")',
        # Another file / the web is never opened from a formula.
        '=INDIRECT("[Book.xlsx]Sheet1!A1")',
        '=INDIRECT("https://example.com/A1")',
        '=INDIRECT("C:\\\\secret.xlsx!A1")',
        '=INDIRECT("SomeName")',
        '=ADDRESS(3,2)', '=ADDRESS(3,2,4)', '=ADDRESS(3,2,2,FALSE)',
        '=ADDRESS(1,1,1,TRUE,"Other")',
        '=ROWS(A1:B4)', '=COLUMNS(A1:B4)',
        '=ROWS(OFFSET(A1,0,0,3,2))',
        '=ISREF(A1)', '=ISREF(OFFSET(A1,1,0))', '=ISREF(1)',
        '=ISREF(INDIRECT("ZZZ99999"))', '=NA()',
        '=ROW(OFFSET(A3,1,0))', '=COLUMN(INDIRECT("B3"))',
        # A broken external reference reads #REF!, not #VALUE!.
        "='[Book.xlsx]Sheet1'!A1",
    ]
    assert _values(formulas) == [
        20, 30, 300, 220, "#REF!", "#REF!", "#REF!", "#VALUE!",
        200, 100, 42, 9, 300, 100, "#REF!", "#REF!", "#REF!",
        "#REF!", "#REF!", "#REF!", "$B$3", "B3", "R3C[2]",
        "Other!$A$1", 4, 2, 3, True, True, False, False, "#N/A",
        4, 2, "#REF!"]


def test_text_formats_numbers_dates_and_times():
    formulas = [
        '=TEXT(1234.567,"#,##0.00")', '=TEXT(0.1234,"0.0%")',
        '=TEXT(-5,"0;[Red]-0")', '=TEXT(1234.5,"$#,##0")',
        '=TEXT(5,"000")', '=TEXT(1.5,"0.00")',
        '=TEXT(0,"0;-0;""zero""")', '=TEXT(-1234.5,"#,##0.00;-#,##0.00")',
        '=TEXT(1234567,"#,##0")', '=TEXT(1234567,"##,##,##0")',
        '=TEXT(1234.567,"0.0,")', '=TEXT(0.25,"# ?/?")',
        '=TEXT(5,"""Rs"" 0.00")', '=TEXT("hi","@")',
        '=TEXT("hi","0.00")', '=TEXT(42,"General")',
        '=TEXT(C1,"yyyy-mm-dd")', '=TEXT(C1,"dd mmm yyyy")',
        '=TEXT(C1,"dddd")', '=TEXT(DATE(2024,12,31),"mm/dd/yy")',
        '=TEXT(0.5,"hh:mm")', '=TEXT(TIME(13,5,9),"h:mm:ss AM/PM")',
        '=TEXT(2.675,"0.00")', '=TEXT(-0.004,"0.00")',
        '=TEXT(1234.5,"0.00E+00")', '=TEXT(0.5,"[h]:mm")',
    ]
    assert _values(formulas) == [
        "1,234.57", "12.3%", "-5", "$1,235", "005", "1.50",
        "zero", "-1,234.50", "1,234,567", "12,34,567", "1.2",
        " 1/4", "Rs 5.00", "hi", "hi", "42", "2024-01-15",
        "15 Jan 2024", "Monday", "12/31/24", "12:00",
        "1:05:09 PM", "2.68", "-0.00", "1.23E+03", "12:00"]


def test_financial_family_matches_libreoffice():
    formulas = [
        '=ROUND(PMT(0.01,12,-1000),2)', '=ROUND(PV(0.01,12,-100),2)',
        '=ROUND(FV(0.01,12,-100),2)', '=ROUND(NPER(0.01,-100,1000),4)',
        '=ROUND(RATE(12,-100,1000),6)', '=ROUND(NPV(0.1,100,100),2)',
        '=ROUND(IRR(D1:D3),6)', '=IRR(B3:B4)',
        '=SLN(1000,100,5)', '=ROUND(IPMT(0.01,1,12,-1000),2)',
        '=ROUND(PPMT(0.01,1,12,-1000),2)', '=DDB(1000,100,5,1)',
        '=PMT(0,12,-1200)', '=PV(0,12,-100)', '=NPER(0,-100,1200)',
        '=ROUND(FV(0.01,12,-100,0,1),2)',
        '=ROUND(XNPV(0.1,D1:D3,C1:C2),2)',  # shape mismatch
        '=SYD(1000,100,5,1)',
        '=ROUND(XNPV(0.1,G1:G3,F1:F3),2)',
        '=ROUND(XIRR(G1:G3,F1:F3),6)',
    ]
    assert _values(formulas) == [
        88.85, 1125.51, 1268.25, 10.5886, 0.029229, 173.55,
        0.063941, "#NUM!", 180, 10.0, 78.85, 400, 100, 1200, 12,
        1280.93, "#VALUE!", 300, 117.46, 0.278159]


def test_array_family_composes_and_spill_ref_reads_it():
    cells = {"AA1": {"v": "=SORT(B1:B4)"}}
    formulas = [
        '=INDEX(SORT(B1:B4,1,-1),1)',
        '=TEXTJOIN(",",TRUE,SORT(B1:B4))',
        '=SUM(UNIQUE(E1:E3))', '=INDEX(UNIQUE(A1:A2),2)',
        '=SUM(FILTER(B1:B4,B1:B4>50))',
        '=FILTER(B1:B4,B1:B4>999)', '=FILTER(B1:B4,B1:B4>999,"none")',
        '=SUM(SEQUENCE(3))', '=INDEX(SEQUENCE(2,3,10,5),2,3)',
        '=SEQUENCE(0)', '=SEQUENCE(500,500)',
        '=INDEX(TRANSPOSE(A1:B1),2,1)',
        '=INDEX(TRANSPOSE(A1:B2),2,1)',
        '=SUM(TAKE(B1:B4,2))', '=SUM(DROP(B1:B4,2))',
        '=SUM(HSTACK(B1:B2,B3:B4))', '=SUM(VSTACK(B1:B2,B3))',
        '=SUM(TOCOL(A3:B4))', '=INDEX(SORTBY(A1:A2,B1:B2,-1),1)',
        # A bare array spills (P32-OFFICE): here the cell below
        # is filled, so it is honestly #SPILL!; the spill
        # reference still reads the whole array.
        '=SORT(B1:B4)', '=SUM(AA1#)', '=INDEX(AA1#,2)',
        '=SUM(B1#)',
    ]
    assert _values(formulas, cells) == [
        200, "5,7,100,200", 16, "Banana", 300, "#CALC!", "none",
        6, 35, "#VALUE!", "#VALUE!", 5, 5, 12, 300, 312,
        112, 330, "Banana", "#SPILL!", 312, 7, "#REF!"]


def test_rules_may_use_new_functions_but_not_external_indirect():
    from backend.spreadsheet import conditional_rule_from_spec
    ok = conditional_rule_from_spec({
        "range": "B1:B4", "kind": "formula",
        "value": "=OFFSET(B1,1,0)>50", "fill": "#ffc7ce"})
    assert "error" not in ok, ok
    ok = conditional_rule_from_spec({
        "range": "B1:B4", "kind": "formula",
        "value": '=IFS(B1>50,"big",TRUE,"small")="big"',
        "fill": "#ffc7ce"})
    assert "error" not in ok, ok
    bad = conditional_rule_from_spec({
        "range": "B1:B4", "kind": "formula",
        "value": '=INDIRECT("[Book.xlsx]Sheet1!A1")>50',
        "fill": "#ffc7ce"})
    assert "another file" in bad.get("error", ""), bad
    bad = conditional_rule_from_spec({
        "range": "B1:B4", "kind": "formula",
        "value": '=WEBSERVICE("https://example.com")="x"',
        "fill": "#ffc7ce"})
    assert "WEBSERVICE" in bad.get("error", ""), bad


def test_xlsx_spelling_prefixes_ifs_switch_and_dynamic_arrays():
    from backend.spreadsheet import evaluate_workbook, export_notes, export_xlsx, import_xlsx
    wb = _wb(['=IFS(B3>50,"big",TRUE,"small")',
              '=SWITCH(2,1,"one",2,"two")',
              '=INDEX(SORT(B1:B4,1,-1),1)',
              '=TEXT(B3,"#,##0.00")', '=ROUND(PMT(0.01,12,-1000),2)',
              '=OFFSET(A3,1,0)'])
    data = export_xlsx(wb)
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        sheet_xml = archive.read(
            "xl/worksheets/sheet1.xml").decode()
    # Excel stores IFS/SWITCH as _xlfn. and the dynamic-array
    # family as _xlfn._xlws.; TEXT/PMT/OFFSET are classic names.
    for needle in ("_xlfn.IFS", "_xlfn.SWITCH", "_xlfn._xlws.SORT"):
        assert needle in sheet_xml, needle
    for bare in ("_xlfn.TEXT", "_xlfn.PMT", "_xlfn.OFFSET"):
        assert bare not in sheet_xml, bare
    back = import_xlsx(data)
    values = evaluate_workbook(back)[0]
    assert [values[f"Z{i}"] for i in range(1, 7)] == [
        "big", "two", 200, "100.00", 88.85, 20]
    # A formula pointing at another file is named in plain words.
    external = _wb(['=INDIRECT("[Book.xlsx]Sheet1!A1")'])
    notes = export_notes(external, "xlsx")
    assert any("another file" in note for note in notes), notes


def test_ods_spelling_round_trips_and_notes_dynamic_arrays():
    from backend.spreadsheet import evaluate_workbook, export_notes, export_ods, import_ods
    wb = _wb(['=IFS(B3>50,"big",TRUE,"small")',
              '=SWITCH(2,1,"one",2,"two")',
              '=INDEX(SORT(B1:B4,1,-1),1)',
              '=TEXT(B3,"#,##0.00")', '=OFFSET(A3,1,0)'])
    data, _ = export_ods(wb)
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        content = archive.read("content.xml").decode()
    # LibreOffice's ODS spelling for IFS/SWITCH (verified by a
    # real conversion); the dynamic-array name is preserved.
    assert "COM.MICROSOFT.IFS" in content
    assert "COM.MICROSOFT.SWITCH" in content
    back = import_ods(data)
    values = evaluate_workbook(back)[0]
    assert [values[f"Z{i}"] for i in range(1, 6)] == [
        "big", "two", 200, "100.00", 20]
    # LibreOffice 24.2 cannot calculate SORT from ODS, so the
    # export names that instead of dropping it silently.
    notes = export_notes(wb, "ods")
    assert any("SORT" in note for note in notes), notes


def test_js_mirror_agrees_on_the_new_formulas():
    formulas = [
        '=IFS(FALSE,"a",TRUE,"b")', '=SWITCH(9,1,"one","other")',
        '=CHOOSE(2,"a","b")', '=OFFSET(A3,1,0)',
        '=SUM(OFFSET(A3,0,0,2,1))', '=INDIRECT("Other!A1")',
        '=INDIRECT("[Book.xlsx]Sheet1!A1")',
        '=ADDRESS(3,2)', '=ROWS(A1:B4)', '=ISREF(A1)',
        '=TEXT(1234.567,"#,##0.00")', '=TEXT(0.1234,"0.0%")',
        '=TEXT(C1,"dd mmm yyyy")', '=TEXT(0.5,"hh:mm")',
        '=TEXT(1234.5,"0.00E+00")', '=TEXT(0.5,"[h]:mm")',
        '=ROUND(XNPV(0.1,G1:G3,F1:F3),2)',
        '=ROUND(PMT(0.01,12,-1000),2)', '=ROUND(IRR(D1:D3),6)',
        '=INDEX(SORT(B1:B4,1,-1),1)', '=SUM(UNIQUE(E1:E3))',
        '=SUM(FILTER(B1:B4,B1:B4>50))', '=SUM(SEQUENCE(3))',
        '=INDEX(TRANSPOSE(A1:B2),2,1)', '=SUM(AA1#)',
        '=SORT(B1:B4)', '=NA()',
    ]
    cells = {"AA1": {"v": "=SORT(B1:B4)"}}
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
         json.dumps(_wb(formulas, cells))],
        cwd=_ROOT, check=False, capture_output=True, text=True,
        timeout=60)
    assert out.returncode == 0, out.stderr
    got = json.loads(out.stdout)
    expected = _values(formulas, cells)
    for i, want in enumerate(expected, 1):
        assert got[f"Z{i}"] == want, (formulas[i - 1], got[f"Z{i}"], want)
