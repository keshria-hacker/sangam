"""P51B102-F features/documents + docs/structure + tabs/journeys.

The @ implicit-intersection operator (and its legacy
SINGLE() spelling) read #VALUE! everywhere: =@A1:A3,
=SUM(@A1:A3), =@Prices, =@INDEX(...), =_xlfn.SINGLE(...)
from an Excel file all failed, although Excel inserts @
into older formulas so they keep their single-value
meaning instead of spilling. Verified against
LibreOffice's silent implicit intersection (XLSX and ODS
in, recalculated): =A1:A3 is 1/3/5 in rows 1/2/3 and
#VALUE! in row 5, =A1:B1 is 1/2 in columns A/B and
#VALUE! in column D, =Data!A1:B3 is Data!B2 in B2 and
#VALUE! in C2/B5, =Prices and =INDEX(A1:B3,0,1) and
=OFFSET(A1:A3,0,0) pick the formula row's cell,
={1;2;3} is the top-left 1 in rows 1/2/5, and a union
=(A1:A3,B1) / bare 3D =Jan:Mar!A1 read #VALUE!.
LibreOffice 24.2 itself preserves the @ and
_xlfn.SINGLE spellings in XLSX/ODS but reads them
#VALUE!/#NAME? (verified both ways); Sangam keeps
Excel's spelling on export, as it does SEQUENCE.
@operand now picks the intersecting cell for a
reference (name/INDEX/OFFSET/INDIRECT/lazy branch/
spill range included, ROW/ISREF/CELL/ROWS of the pick
point at it, aggregates treat the pick as a reference),
returns a single value as itself, and picks an array's
top-left; union/3D operands stay #VALUE!. Docs
re-based to batches 1-101 / 80409d213 / 997 MD.
Tabs/journeys live results are in P51B102-F.md.
"""
import io
import json
import os
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

_FORMS = {
    "C1": "=@A1:A3", "C2": "=SUM(@A1:A3)", "C3": "=@Prices",
    "C5": "=@A1:A3", "A5": "=@A1:B1", "B5": "=@A1:B1",
    "D5": "=@A1:B1", "E1": "=@D1#", "E2": "=@D1#",
    "E5": "=@D1#", "F1": "=@SUM(A1:A3)",
    "F2": "=@INDEX(A1:B3,0,1)", "F3": "=@IF(TRUE,A1:A3)",
    "F4": "=@IF(FALSE,A1:A3)", "G1": "=@{1;2;3}",
    "G2": "=@SEQUENCE(3)", "G3": "=SINGLE(A1:A3)",
    "G5": "=_xlfn.SINGLE(A1:A3)", "H1": "=@(A1:A3,B1)",
    "H2": "=@UnionName", "H3": "=@Jan:Mar!A1",
    "I2": "=ROW(@A1:A3)", "I3": "=ISREF(@A1:A3)",
    "I4": "=ISREF(@{1;2})",
    "J2": '=CELL("address",@A1:A3)', "J3": "=ROWS(@A1:A3)",
    "K1": "=@A1:A3%", "K2": "=-@A1:A3", "K3": "=@@A1:A3",
    "L1": "=@5", "L2": '=@"x"', "L3": "=@TRUE",
    "M2": "=@Data!A1:B3", "O2": "=@A:A", "A8": "=@1:1",
    "B8": "=@1:1", "P2": "=SUM(@A1:A3,@B1:B3)",
    "Q2": "=@UnknownName", "R2": "=@NoSheet!A1:A3",
    "S2": "=@CHOOSE(1,A1:A3)", "T2": "=@OFFSET(A1:A3,0,1)",
    "U9": "=@A9:A11", "V2": "=AREAS(@A1:A3)",
    "W2": "=INDEX(@A1:A3,1)", "X2": "=OFFSET(@A1:A3,1,0)",
}
_VALUES = {
    "C1": 1, "C2": 3, "C3": 5, "C5": "#VALUE!", "A5": 1,
    "B5": 2, "D5": "#VALUE!", "E1": 1, "E2": 2,
    "E5": "#VALUE!", "F1": 9, "F2": 3, "F3": 5,
    "F4": False, "G1": 1, "G2": 1, "G3": 5,
    "G5": "#VALUE!", "H1": "#VALUE!", "H2": "#VALUE!",
    "H3": "#VALUE!", "I2": 2, "I3": True, "I4": False,
    "J2": "$A$2", "J3": 1, "K1": 0.01, "K2": -3, "K3": 5,
    "L1": 5, "L2": "x", "L3": True, "M2": "#VALUE!",
    "O2": 3, "A8": 1, "B8": 2, "P2": 7, "Q2": "#NAME?",
    "R2": "#REF!", "S2": 3, "T2": 4, "U9": 0, "V2": 1,
    "W2": 3, "X2": 5,
}
_NAMES = [{"name": "Prices", "ref": "Sheet1!A1:A3"},
          {"name": "UnionName",
           "ref": "(Sheet1!A1:A3,Sheet1!B1)"}]


def _wb():
    from backend.spreadsheet import normalize_workbook
    cells = {"A1": {"v": 1}, "B1": {"v": 2},
             "A2": {"v": 3}, "B2": {"v": 4},
             "A3": {"v": 5}, "B3": {"v": 6},
             "D1": {"v": "=SEQUENCE(3)"}}
    for ref, form in _FORMS.items():
        cells[ref] = {"v": form}
    return normalize_workbook(
        {"sangam_sheet": 1, "active": 0, "names": _NAMES,
         "sheets": [
             {"name": "Sheet1", "cells": cells},
             {"name": "Data", "cells": {
                 "A1": {"v": 100}, "B1": {"v": 200},
                 "A2": {"v": 300}, "B2": {"v": 400},
                 "A3": {"v": 500}, "B3": {"v": 600}}},
             {"name": "Jan", "cells": {"A1": {"v": 1}}},
             {"name": "Feb", "cells": {"A1": {"v": 10}}},
             {"name": "Mar", "cells": {"A1": {"v": 100}}}]})


_EXPECTED = {"A1": 1, "B1": 2, "A2": 3, "B2": 4,
             "A3": 5, "B3": 6, "D1": 1, "D2": 2, "D3": 3,
             **_VALUES}


def test_implicit_intersection_calculates():
    from backend.spreadsheet import (evaluate_workbook,
                                     normalize_workbook)
    assert evaluate_workbook(_wb())[0] == _EXPECTED
    # Two-dimensional pick needs row and column both
    # inside (LibreOffice-verified on Data!A1:B3).
    wb = normalize_workbook(
        {"sangam_sheet": 1, "active": 0, "sheets": [
            {"name": "Sheet1", "cells": {
                "B2": {"v": "=@Data!A1:B3"},
                "C2": {"v": "=@Data!A1:B3"},
                "B5": {"v": "=@Data!A1:B3"},
                "A5": {"v": "=@Data!A1:B1"}}},
            {"name": "Data", "cells": {
                "A1": {"v": 100}, "B1": {"v": 200},
                "A2": {"v": 300}, "B2": {"v": 400},
                "A3": {"v": 500}, "B3": {"v": 600}}}]})
    # B5 holds the 2-D form; A5 the horizontal form.
    values = evaluate_workbook(wb)[0]
    assert values["B2"] == 400
    assert values["C2"] == "#VALUE!"
    assert values["B5"] == "#VALUE!"
    assert values["A5"] == 100
    # The pick is a reference to aggregates: COUNT/SUM
    # ignore its error/text/boolean as COUNT(A1)/SUM(A1)
    # do, while @5/@"x"/@TRUE stay direct scalars.
    cells = {"A1": {"v": "=1/0"}, "A2": {"v": "x"},
             "A3": {"v": "TRUE"}}
    forms = {"C1": "=COUNT(@A1:A3)", "C2": "=COUNT(@A1:A3)",
             "C3": "=COUNT(@A1:A3)", "D1": "=COUNTA(@A1:A3)",
             "E1": "=SUM(@A1:A3)", "E2": "=SUM(@A1:A3)",
             "E3": "=SUM(@A1:A3)", "F1": "=SUM(@5)",
             "F2": '=SUM(@"x")', "F3": "=SUM(@TRUE)",
             "G5": "=COUNT(@A1:A3)"}
    for ref, form in forms.items():
        cells[ref] = {"v": form}
    wb = normalize_workbook(
        {"sangam_sheet": 1, "active": 0,
         "sheets": [{"name": "Sheet1", "cells": cells}]})
    values = evaluate_workbook(wb)[0]
    assert [values[r] for r in
            ("C1", "C2", "C3", "D1", "E1", "E2", "E3",
             "F1", "F2", "F3", "G5")] == [
        0, 0, 0, 1, "#DIV/0!", 0, 0, 5, "#VALUE!", 1,
        "#VALUE!"]


def test_implicit_spellings_both_ways():
    from backend.document import odf_formula_to_excel
    from backend.spreadsheet import excel_formula_to_odf
    # The spellings LibreOffice itself writes for @ and
    # _xlfn.SINGLE in ODS (verified by conversion).
    assert excel_formula_to_odf("=@A1:A3") == "of:=@[.A1:.A3]"
    assert excel_formula_to_odf("=SUM(@A1:A3)") == \
        "of:=SUM(@[.A1:.A3])"
    assert excel_formula_to_odf("=SINGLE(A1:A3)") == \
        "of:=_xlfn.SINGLE([.A1:.A3])"
    assert excel_formula_to_odf("=@Prices") == "of:=@Prices"
    assert odf_formula_to_excel("of:=@[.A1:.A3]") == "=@A1:A3"
    assert odf_formula_to_excel("of:=SUM(@[.A1:.A3])") == \
        "=SUM(@A1:A3)"
    assert odf_formula_to_excel(
        "of:=_xlfn.SINGLE([.A1:.A3])") == "=SINGLE(A1:A3)"
    assert odf_formula_to_excel(
        "of:=COM.MICROSOFT.SINGLE([.A1:.A3])") == \
        "=SINGLE(A1:A3)"
    assert odf_formula_to_excel("of:=@Prices") == "=@Prices"


def test_excel_style_xlsx_import():
    from backend.spreadsheet import (evaluate_workbook,
                                     import_sheet_file)
    # An XLSX as Excel writes it: @ forms, the legacy
    # _xlfn.SINGLE form, and a defined name.
    from openpyxl import Workbook
    from openpyxl.workbook.defined_name import DefinedName
    book = Workbook()
    sheet = book.active
    sheet.title = "Sheet1"
    for ref, value in (("A1", 1), ("B1", 2), ("A2", 3),
                       ("B2", 4), ("A3", 5), ("B3", 6)):
        sheet[ref] = value
    for ref in ("C1", "C2", "C3", "C5", "G3", "G5", "P2"):
        sheet[ref] = _FORMS[ref]
    book.defined_names["Prices"] = DefinedName(
        name="Prices", attr_text="Sheet1!$A$1:$A$3")
    buf = io.BytesIO()
    book.save(buf)
    wb = import_sheet_file("excel.xlsx", buf.getvalue())
    values = evaluate_workbook(wb)[0]
    for ref in ("C1", "C2", "C3", "C5", "G3", "G5", "P2"):
        assert values[ref] == _VALUES[ref], ref


def test_implicit_ods_xlsx_round_trip():
    from backend.spreadsheet import (evaluate_workbook,
                                     export_ods, export_xlsx,
                                     import_sheet_file)
    ods = import_sheet_file("s.ods", export_ods(_wb())[0])
    assert evaluate_workbook(ods)[0] == _EXPECTED
    xlsx = import_sheet_file("s.xlsx", export_xlsx(_wb()))
    assert evaluate_workbook(xlsx)[0] == _EXPECTED
    assert xlsx["sheets"][0]["cells"]["C1"]["v"] == "=@A1:A3"
    # SINGLE rides _xlfn. in XLSX, as Excel stored it.
    assert xlsx["sheets"][0]["cells"]["G3"]["v"] == \
        "=_xlfn.SINGLE(A1:A3)"


def test_js_grid_matches_implicit_forms():
    script = """
import { evaluateWorkbook, parseWorkbook }
  from './mainfiles/frontend/js/features/create/spreadsheet_core.js';
const cells={A1:{v:'1'},B1:{v:'2'},A2:{v:'3'},B2:{v:'4'},
A3:{v:'5'},B3:{v:'6'},D1:{v:'=SEQUENCE(3)'}};
const forms=%s;
for (const [ref, form] of Object.entries(forms)) {
  cells[ref]={v:form};
}
const wb=parseWorkbook(JSON.stringify({sangam_sheet:1,
names:%s,
sheets:[{name:'Sheet1',cells},
{name:'Data',cells:{A1:{v:'100'},B1:{v:'200'},A2:{v:'300'},
B2:{v:'400'},A3:{v:'500'},B3:{v:'600'}}},
{name:'Jan',cells:{A1:{v:'1'}}},
{name:'Feb',cells:{A1:{v:'10'}}},
{name:'Mar',cells:{A1:{v:'100'}}}]}));
console.log(JSON.stringify(evaluateWorkbook(wb)[0]));
""" % (json.dumps(_FORMS), json.dumps(_NAMES))
    out = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        cwd=_ROOT, capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    vals = json.loads(out.stdout.strip().splitlines()[0])
    assert vals == _EXPECTED


def test_docs_current_to_batch101():
    def read(rel):
        return (_ROOT / rel).read_text(encoding="utf-8")
    for rel in ("README.md", "docs/README.md",
                "docs/planning/HANDOVER.md", "ARCHITECTURE.md"):
        text = read(rel)
        assert "80409d213" in text, rel
        assert "dca1e77e6" in text, rel  # batch-100 seam
        assert "24bbb36f0" in text, rel  # batch-99 seam
        assert "729" in text and "4 Partial" in text, rel
    assert "batches 1–101 merged" in read("README.md")
    assert "1,491 test" in read("README.md")
    assert "3,818 commits" in read("ARCHITECTURE.md")
    assert "449,082" in read("ARCHITECTURE.md")
    index = read("docs/README.md")
    assert "997 tracked" in index and "986 tracked" in index
    assert "| `docs/planning/` | 890 |" in index  # P51B103-F
    assert "875 → 886" in index and "886 → 890" in index
    links = read("docs/planning/ALL_GIVEN_LINKS.md")
    nums = [int(n) for n in re.findall(r"^\|\s*(\d+)\s*\|",
                                       links, re.M)]
    assert nums == list(range(1, 123))
    assert "count stays 122" in links
    assert "80409d213" in links
    rows = json.loads(read(
        "docs/planning/FEATURE_TRACEABILITY.json"))
    assert Counter(r["observed_status"] for r in rows) == {
        "Implemented": 729, "Partially implemented": 4}
