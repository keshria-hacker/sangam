"""P51B100-F features/documents + docs/structure + tabs/journeys.

Bare (unparenthesised) union was broken on import:
LibreOffice writes SUM([.A1]~[.B2]) in ODS and
=SUM(A1~B2) in the XLSX it writes, and a bare ~ -> ,
rewrite turned the union into extra arguments, so
INDEX/LARGE/AREAS/ROWS/ISREF read wrong and a top-level
=[.A1]~[.B2] imported as =A1,B2 (#VALUE!). Verified
against LibreOffice (ODS in, recalculated, cached
values stripped; XLSX out read back): SUM(A1~B2) 5,
INDEX(A1~B2,1,1,2) 4, INDEX(A1:B2~D1:E2,1,1,2) 10,
LARGE(A1~B2,1) 4, ROWS(A1~B2) Err:504, ISREF TRUE,
AREAS 2, SUM(A1~B2~D1) 15, COUNT 2, and the
2-argument INDEX over a union reads a one-row/one-
column first area as a vector (INDEX(A1~B2,1) 1, ,2)
#REF!, INDEX(A1:B1~D1:E1,2) 2, INDEX(A1:A2~D1:D2,2)
3) while a two-dimensional first area is #VALUE!.
Import now canonicalises a bare ~ chain to Excel's
parenthesised comma union (cells, defined names and
conditional-format formulas in XLSX; every ODS
formula), the already-parenthesised spelling is
unchanged, and INDEX's vector-area form matches in
backend + JS. Docs re-based to batches 1-99 /
24bbb36f0 / 986 MD. Tabs/journeys live results are
in P51B100-F.md.
"""
import io
import json
import os
import re
import subprocess
import sys
import zipfile
from collections import Counter
from pathlib import Path

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

_FORMS = ["=SUM((A1,B2))", "=INDEX((A1,B2),1,1,2)",
          "=INDEX((A1:B2,D1:E2),1,1,2)", "=LARGE((A1,B2),1)",
          "=ROWS((A1,B2))", "=ISREF((A1,B2))",
          "=AREAS((A1,B2))", "=SUM((A1,B2,D1))",
          "=INDEX((A1,B2),1)", "=INDEX((A1,B2),2)",
          "=INDEX((A1:B1,D1:E1),2)",
          "=INDEX((A1:A2,D1:D2),2)",
          "=INDEX((A1:B2,D1:E2),2)", "=INDEX((A1,B2),0)",
          "=COUNT((A1,B2))", "=SUM((A1:B2 B1:B2,D1))",
          "=SUM((INDEX(A1:B2,0,1),D1))", "=SUM((Prices,D1))",
          "=ROW(INDEX((A1,B2),1))",
          '=CELL("address",INDEX((A1,B2),1,1,2))']
_VALUES = [5, 4, 10, 4, "#VALUE!", True, 2, 15, 1, "#REF!",
           2, 3, "#VALUE!", 1, 2, 16, 14, 15, 1, "$B$2"]


def _wb():
    from backend.spreadsheet import normalize_workbook
    cells = {"A1": {"v": 1}, "B1": {"v": 2},
             "A2": {"v": 3}, "B2": {"v": 4},
             "D1": {"v": 10}, "E1": {"v": 20},
             "D2": {"v": 30}, "E2": {"v": 40}}
    for i, form in enumerate(_FORMS):
        cells[f"G{i + 1}"] = {"v": form}
    return normalize_workbook(
        {"sangam_sheet": 1, "active": 0,
         "names": [{"name": "Prices",
                    "ref": "(Sheet1!A1,Sheet1!B2)"}],
         "sheets": [{"name": "Sheet1", "cells": cells}]})


_EXPECTED = {"A1": 1, "B1": 2, "A2": 3, "B2": 4,
             "D1": 10, "E1": 20, "D2": 30, "E2": 40,
             **{f"G{i + 1}": value
                for i, value in enumerate(_VALUES)}}


def test_bare_union_canonical_forms_calculate():
    from backend.spreadsheet import evaluate_workbook
    assert evaluate_workbook(_wb())[0] == _EXPECTED


def test_bare_union_spellings_both_ways():
    from backend.document import (odf_formula_to_excel,
                                  wrap_bare_union)
    from backend.spreadsheet import excel_formula_to_odf
    # LibreOffice's bare ODS spellings (verified above).
    assert odf_formula_to_excel("of:=SUM([.A1]~[.B2])") == \
        "=SUM((A1,B2))"
    assert odf_formula_to_excel("of:=[.A1]~[.B2]") == \
        "=(A1,B2)"
    assert odf_formula_to_excel(
        "of:=INDEX([.A1:B2]~[.D1:E2];1;1;2)") == \
        "=INDEX((A1:B2,D1:E2),1,1,2)"
    assert odf_formula_to_excel(
        "of:=SUM([.A1]~[.B2]~[.D1])") == "=SUM((A1,B2,D1))"
    assert odf_formula_to_excel(
        "of:=SUM([.A1:B2]![.B1:B2]~[.D1])") == \
        "=SUM((A1:B2 B1:B2,D1))"
    assert odf_formula_to_excel(
        "of:=SUM(INDEX([.A1:B2];0;1)~[.D1])") == \
        "=SUM((INDEX(A1:B2,0,1),D1))"
    assert odf_formula_to_excel(
        "of:=SUM([$'My Sheet'.A1]~[.B2])") == \
        "=SUM(('My Sheet'!A1,B2))"
    assert odf_formula_to_excel(
        "of:=SUM([.1:.1]~[.2:.2])") == "=SUM((1:1,2:2))"
    # The parenthesised spelling every exporter writes
    # is unchanged, both ways.
    assert odf_formula_to_excel(
        "of:=SUM(([.A1]~[.B2]))") == "=SUM((A1,B2))"
    assert excel_formula_to_odf("=SUM((A1,B2))") == \
        "of:=SUM(([.A1]~[.B2]))"
    # LibreOffice's XLSX spelling, and ~ in text is text.
    assert wrap_bare_union("=SUM(A1~B2)") == "=SUM((A1,B2))"
    assert wrap_bare_union("Sheet1!$A$1~Sheet1!$B$2") == \
        "(Sheet1!$A$1,Sheet1!$B$2)"
    assert wrap_bare_union('=COUNTIF(A1:A9,"~*")') == \
        '=COUNTIF(A1:A9,"~*")'
    assert wrap_bare_union('=SUM(A1~B2)&"a~b"') == \
        '=SUM((A1,B2))&"a~b"'


def test_libreoffice_style_xlsx_and_ods_import():
    from backend.spreadsheet import (evaluate_workbook,
                                     export_ods,
                                     import_sheet_file)
    # An XLSX as LibreOffice writes it: bare ~ unions in
    # cells and in a defined name.
    from openpyxl import Workbook
    from openpyxl.workbook.defined_name import DefinedName
    book = Workbook()
    sheet = book.active
    sheet.title = "Sheet1"
    for ref, value in (("A1", 1), ("B1", 2), ("A2", 3),
                       ("B2", 4), ("D1", 10), ("E1", 20),
                       ("D2", 30), ("E2", 40)):
        sheet[ref] = value
    # Each canonical union spelled the bare LibreOffice
    # way: ((A,B)) -> (A~B), ((A,B),x) -> (A~B,x).
    bare = ["=SUM(A1~B2)", "=INDEX(A1~B2,1,1,2)",
            "=INDEX(A1:B2~D1:E2,1,1,2)", "=LARGE(A1~B2,1)",
            "=ROWS(A1~B2)", "=ISREF(A1~B2)",
            "=AREAS(A1~B2)", "=SUM(A1~B2~D1)",
            "=INDEX(A1~B2,1)", "=INDEX(A1~B2,2)",
            "=INDEX(A1:B1~D1:E1,2)",
            "=INDEX(A1:A2~D1:D2,2)",
            "=INDEX(A1:B2~D1:E2,2)", "=INDEX(A1~B2,0)",
            "=COUNT(A1~B2)", "=SUM(A1:B2 B1:B2~D1)",
            "=SUM(INDEX(A1:B2,0,1)~D1)",
            "=SUM(Prices~D1)",
            "=ROW(INDEX(A1~B2,1))",
            '=CELL("address",INDEX(A1~B2,1,1,2))']
    for i, form in enumerate(bare):
        sheet[f"G{i + 1}"] = form
    book.defined_names["Prices"] = DefinedName(
        name="Prices", attr_text="Sheet1!$A$1~Sheet1!$B$2")
    buf = io.BytesIO()
    book.save(buf)
    wb = import_sheet_file("lo.xlsx", buf.getvalue())
    assert wb["sheets"][0]["cells"]["G1"]["v"] == \
        "=SUM((A1,B2))"
    assert evaluate_workbook(wb)[0] == _EXPECTED
    # A bare-union ODS: patch Sangam's own export to
    # LibreOffice's bare spelling, strip cached values.
    data, _ = export_ods(_wb())
    archive = zipfile.ZipFile(io.BytesIO(data))
    xml = archive.read("content.xml").decode()
    xml = xml.replace("(([.A1]~[.B2]))", "([.A1]~[.B2])")
    xml = xml.replace("(([.A1:B2]~[.D1:E2]);",
                      "([.A1:B2]~[.D1:E2];")
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w",
                         zipfile.ZIP_DEFLATED) as target:
        for name in archive.namelist():
            payload = xml.encode() if name == "content.xml" \
                else archive.read(name)
            if name == "mimetype":
                target.writestr(zipfile.ZipInfo(name), payload,
                                compress_type=zipfile.ZIP_STORED)
            else:
                target.writestr(name, payload)
    wb = import_sheet_file("lo.ods", out.getvalue())
    assert evaluate_workbook(wb)[0] == _EXPECTED


def test_bare_union_ods_xlsx_round_trip():
    from backend.spreadsheet import (evaluate_workbook,
                                     export_ods, export_xlsx,
                                     import_sheet_file)
    ods = import_sheet_file("s.ods", export_ods(_wb())[0])
    assert evaluate_workbook(ods)[0] == _EXPECTED
    xlsx = import_sheet_file("s.xlsx", export_xlsx(_wb()))
    assert evaluate_workbook(xlsx)[0] == _EXPECTED
    assert xlsx["sheets"][0]["cells"]["G1"]["v"] == \
        "=SUM((A1,B2))"


def test_js_grid_matches_bare_union_forms():
    script = """
import { evaluateWorkbook, parseWorkbook }
  from './mainfiles/frontend/js/features/create/spreadsheet_core.js';
const cells={A1:{v:'1'},B1:{v:'2'},A2:{v:'3'},B2:{v:'4'},
D1:{v:'10'},E1:{v:'20'},D2:{v:'30'},E2:{v:'40'}};
const forms=%s;
forms.forEach((f,i)=>cells['G'+(i+1)]={v:f});
const wb=parseWorkbook(JSON.stringify({sangam_sheet:1,
names:[{name:'Prices',ref:'(Sheet1!A1,Sheet1!B2)'}],
sheets:[{name:'Sheet1',cells}]}));
console.log(JSON.stringify(evaluateWorkbook(wb)[0]));
""" % json.dumps(_FORMS)
    out = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        cwd=_ROOT, capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    vals = json.loads(out.stdout.strip().splitlines()[0])
    assert vals == _EXPECTED


def test_docs_current_to_batch99():
    def read(rel):
        return (_ROOT / rel).read_text(encoding="utf-8")
    for rel in ("README.md", "docs/README.md",
                "docs/planning/HANDOVER.md", "ARCHITECTURE.md"):
        text = read(rel)
        assert "24bbb36f0" in text, rel
        assert "bec27168b" in text, rel  # batch-98 seam
        assert "756aa264e" in text, rel  # batch-97 seam
        assert "729" in text and "4 Partial" in text, rel
    assert "batches 1–99 merged" in read("README.md")
    assert "1,482 test" in read("README.md")
    assert "3,796 commits" in read("ARCHITECTURE.md")
    index = read("docs/README.md")
    assert "986 tracked" in index and "981 tracked" in index
    assert "875 → 886" in index  # P51B102-F re-audit
    links = read("docs/planning/ALL_GIVEN_LINKS.md")
    nums = [int(n) for n in re.findall(r"^\|\s*(\d+)\s*\|",
                                       links, re.M)]
    assert nums == list(range(1, 123))
    assert "count stays 122" in links
    assert "24bbb36f0" in links
    rows = json.loads(read(
        "docs/planning/FEATURE_TRACEABILITY.json"))
    assert Counter(r["observed_status"] for r in rows) == {
        "Implemented": 729, "Partially implemented": 4}
