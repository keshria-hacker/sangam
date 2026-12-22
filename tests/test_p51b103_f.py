"""P51B103-F features/documents + docs/structure + tabs/journeys.

The spill operator A1# was only half a reference. Excel
stores it in XLSX as _xlfn.ANCHORARRAY(A1), which read
#NAME? here, while Sangam exported a literal A1# Excel
does not store. ROW/COLUMN/ISREF/AREAS/CELL/OFFSET of
A1# read #VALUE!/FALSE, INDIRECT("A1#") read #REF!, the
intersection A1# A2:A3 and range A1#:A3 read #VALUE!, a
scalar formula anchor read its value, an error anchor
propagated its error and a blocked anchor read #SPILL!
to its readers (a reader placed before its blocked
anchor even spilled the array) — Excel reads #REF! for
every anchor with no spill range. An array result's
error elements (SEQUENCE(3)/0) never spilled at all.
LibreOffice 24.2 cannot calculate A1# (verified XLSX and
ODS in, recalculated: #VALUE! everywhere) and mangles it
on save — SUM(A1#) returns as SUM(A1#)) and
SUM(OFFSET(A1#,1,0)) as SUM(OFFSET(A1#;1;0)))) in XLSX —
so a Sangam -> LibreOffice -> Sangam round-trip read
#VALUE! for every spill formula; that shape now repairs
on import. Docs re-based to batches 1-102 / 5d4e4e79c /
1,001 MD. Tabs/journeys live results are in P51B103-F.md.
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

_FORMS = {
    "C1": "=SUM(A1#)", "C2": "=ROWS(A1#)",
    "C3": "=COLUMNS(A1#)", "C4": "=ISREF(A1#)",
    "C5": "=AREAS(A1#)", "C6": '=CELL("address",A1#)',
    "C7": "=SUM(OFFSET(A1#,1,0))",
    "C8": '=SUM(INDIRECT("A1#"))',
    "C9": "=SUM(A1# A2:A3)", "C10": "=SUM(A1#:A3)",
    "D1": "=A1#", "E1": "=ROW(A1#)",
    "F1": "=COLUMN(A1#)", "G1": "=INDEX(A1#,2)",
    "G2": "=ROW(INDEX(A1#,2))",
    "G3": "=ISREF(INDEX(A1#,2))",
    "H1": "=SUM(_xlfn.ANCHORARRAY(A1))",
    "H2": "=SUM(ANCHORARRAY(Data!A1))",
    "I1": "=SUM(Data!A1#)",
    "J1": "=SUM(A6#)", "J2": "=SUM(A7#)",
    "J3": "=SUM(A8#)", "J4": "=SUM(A9#)",
    "J5": "=SUM(A11#)", "J6": "=SUM(A2#)",
    "J7": "=SUM(K1#)", "J8": "=SUM(K2#)",
    "J9": "=COUNT(L1#)", "J10": "=SUM(L1#)",
    "J11": "=COUNTA(L1#)", "M1": "=A9#",
    "N2": "=@A1#", "N5": "=@A1#",
    "O1": '=SUM(INDIRECT("R1C1#",FALSE))',
    "P1": "=SUM(Spill)", "P2": "=ROWS(Spill)",
}
_ANCHORS = {
    "A1": "=SEQUENCE(3)", "A6": 5, "A7": "=1+2",
    "A8": "=1/0", "A9": "=SEQUENCE(3)", "A10": 99,
    "K1": "=SEQUENCE(1)", "K2": "={5}",
    "L1": "=SEQUENCE(3)/0",
}
_VALUES = {
    "C1": 6, "C2": 3, "C3": 1, "C4": True, "C5": 1,
    "C6": "$A$1", "C7": 5, "C8": 6, "C9": 5, "C10": 6,
    "D1": 1, "E1": 1, "F1": 1, "G1": 2, "G2": 2,
    "G3": True, "H1": 6, "H2": 3, "I1": 3,
    "J1": "#REF!", "J2": "#REF!", "J3": "#REF!",
    "J4": "#REF!", "J5": "#REF!", "J6": "#REF!",
    "J7": 1, "J8": 5, "J9": 0, "J10": "#DIV/0!",
    "J11": 3, "M1": "#REF!", "N2": 2, "N5": "#VALUE!",
    "O1": 6, "P1": 6, "P2": 3,
}
_NAMES = [{"name": "Spill", "ref": "Sheet1!$A$1#"}]


def _wb():
    from backend.spreadsheet import normalize_workbook
    cells = {ref: {"v": form}
             for ref, form in {**_ANCHORS, **_FORMS}.items()}
    return normalize_workbook(
        {"sangam_sheet": 1, "active": 0, "names": _NAMES,
         "sheets": [
             {"name": "Sheet1", "cells": cells},
             {"name": "Data", "cells": {
                 "A1": {"v": "=SEQUENCE(2)"}}}]})


_EXPECTED = {"A1": 1, "A2": 2, "A3": 3, "A6": 5,
             "A7": 3, "A8": "#DIV/0!", "A9": "#SPILL!",
             "A10": 99, "K1": 1, "K2": 5,
             "L1": "#DIV/0!", "L2": "#DIV/0!",
             "L3": "#DIV/0!", "D2": 2, "D3": 3,
             "E2": 2, "E3": 3, **_VALUES}


def test_spill_reference_calculates():
    from backend.spreadsheet import evaluate_workbook
    assert evaluate_workbook(_wb())[0] == _EXPECTED


def test_excel_anchorarray_xlsx_import_and_export():
    from backend.spreadsheet import (evaluate_workbook,
                                     export_xlsx,
                                     import_sheet_file)
    # An XLSX as Excel writes it: _xlfn.ANCHORARRAY for
    # A1#, including inside a defined name.
    from openpyxl import Workbook
    from openpyxl.workbook.defined_name import DefinedName
    book = Workbook()
    sheet = book.active
    sheet.title = "Sheet1"
    sheet["A1"] = "=_xlfn._xlws.SEQUENCE(3)"
    sheet["C1"] = "=SUM(_xlfn.ANCHORARRAY(A1))"
    sheet["D1"] = "=_xlfn.ANCHORARRAY(A1)"
    sheet["E1"] = "=SUM(Spill)"
    book.defined_names["Spill"] = DefinedName(
        name="Spill",
        attr_text="_xlfn.ANCHORARRAY(Sheet1!$A$1)")
    buf = io.BytesIO()
    book.save(buf)
    wb = import_sheet_file("excel.xlsx", buf.getvalue())
    values = evaluate_workbook(wb)[0]
    assert [values[ref] for ref in ("C1", "D1", "D2",
                                    "D3", "E1")] == \
        [6, 1, 2, 3, 6]
    # Sangam's own XLSX export stores Excel's spelling,
    # never a literal A1#.
    data = export_xlsx(_wb())
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        sheet_xml = archive.read(
            "xl/worksheets/sheet1.xml").decode()
        book_xml = archive.read("xl/workbook.xml").decode()
    assert "SUM(_xlfn.ANCHORARRAY(A1))" in sheet_xml
    assert "SUM(A1#)" not in sheet_xml
    assert "_xlfn.ANCHORARRAY(Sheet1!$A$1)" in book_xml
    back = import_sheet_file("s.xlsx", data)
    assert evaluate_workbook(back)[0] == _EXPECTED
    assert back["sheets"][0]["cells"]["C1"]["v"] == \
        "=SUM(_xlfn.ANCHORARRAY(A1))"


def test_spill_ods_round_trip_and_libreoffice_mangle():
    from backend.spreadsheet import (evaluate_workbook,
                                     export_ods,
                                     import_sheet_file)
    data = export_ods(_wb())[0]
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        content = archive.read("content.xml").decode()
    # ODS spells the spill [.A1]# (LibreOffice's own).
    assert "SUM([.A1]#)" in content
    ods = import_sheet_file("s.ods", data)
    assert evaluate_workbook(ods)[0] == _EXPECTED
    # LibreOffice 24.2 mangles spill formulas on save
    # (verified): SUM(A1#) -> SUM(A1#)) in both formats,
    # SUM(OFFSET(A1#,1,0)) -> SUM(OFFSET(A1#;1;0)))) in
    # XLSX. Both repair on import; strings are untouched.
    from openpyxl import Workbook
    book = Workbook()
    sheet = book.active
    sheet["A1"] = "=SEQUENCE(3)"
    sheet["C1"] = "=SUM(A1#))"
    sheet["C2"] = "=SUM(OFFSET(A1#;1;0))))"
    sheet["C3"] = '=SUM(A1#)&"x;y)"'
    buf = io.BytesIO()
    book.save(buf)
    wb = import_sheet_file("lo.xlsx", buf.getvalue())
    values = evaluate_workbook(wb)[0]
    assert [values["C1"], values["C2"]] == [6, 5]
    assert wb["sheets"][0]["cells"]["C3"]["v"] == \
        '=SUM(A1#)&"x;y)"'
    mangled = content.replace("SUM([.A1]#)",
                              "SUM([.A1]#))", 1)
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as src, \
            zipfile.ZipFile(out, "w") as dst:
        for item in src.infolist():
            payload = src.read(item.filename)
            if item.filename == "content.xml":
                payload = mangled.encode()
            dst.writestr(item, payload)
    wb = import_sheet_file("lo.ods", out.getvalue())
    assert evaluate_workbook(wb)[0]["C1"] == 6


def test_js_grid_matches_spill_forms():
    script = """
import { evaluateWorkbook, parseWorkbook }
  from './mainfiles/frontend/js/features/create/spreadsheet_core.js';
const cells={};
for (const [ref, form] of Object.entries(%s)) {
  cells[ref]={v:String(form)};
}
const wb=parseWorkbook(JSON.stringify({sangam_sheet:1,
names:%s,
sheets:[{name:'Sheet1',cells},
{name:'Data',cells:{A1:{v:'=SEQUENCE(2)'}}}]}));
console.log(JSON.stringify(evaluateWorkbook(wb)[0]));
""" % (json.dumps({**_ANCHORS, **_FORMS}),
       json.dumps(_NAMES))
    out = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        cwd=_ROOT, capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    vals = json.loads(out.stdout.strip().splitlines()[0])
    assert vals == _EXPECTED


def test_docs_current_to_batch102():
    def read(rel):
        return (_ROOT / rel).read_text(encoding="utf-8")
    for rel in ("README.md", "docs/README.md",
                "docs/planning/HANDOVER.md", "ARCHITECTURE.md"):
        text = read(rel)
        assert "5d4e4e79c" in text, rel
        assert "80409d213" in text, rel  # batch-101 seam
        assert "dca1e77e6" in text, rel  # batch-100 seam
        assert "729" in text and "4 Partial" in text, rel
    assert "batches 1–102 merged" in read("README.md")
    assert "1,494" in read("README.md")
    assert "3,826 commits" in read("ARCHITECTURE.md")
    assert "449,082" in read("ARCHITECTURE.md")
    index = read("docs/README.md")
    assert "1,001 tracked" in index and "997 tracked" in index
    assert "| `docs/planning/` | 890 |" in index
    assert "886 → 890" in index
    links = read("docs/planning/ALL_GIVEN_LINKS.md")
    nums = [int(n) for n in re.findall(r"^\|\s*(\d+)\s*\|",
                                       links, re.M)]
    assert nums == list(range(1, 123))
    assert "count stays 122" in links
    assert "5d4e4e79c" in links
    rows = json.loads(read(
        "docs/planning/FEATURE_TRACEABILITY.json"))
    assert Counter(r["observed_status"] for r in rows) == {
        "Implemented": 729, "Partially implemented": 4}
