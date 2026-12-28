"""P51B105-F features/documents + docs/structure + tabs/journeys.

Union/3D remainders from P51B100-F..P51B104-F. Probed
first in LibreOffice 24.2 (XLSX in, no cached values,
recalculated): a bare union =(A1,B2), bare 3D
=Jan:Mar!A1 and bare union name =Prices all read
#VALUE! there, and union arithmetic SUM((A1,B2)+1) /
SUM(-(A1,B2)) reads #VALUE! — Sangam spilled/flattened
all of them. ROWS(Jan:Mar!A1:B2) is 6 and COLUMNS 6
(each dimension times the sheet count; Sangam read the
flattened 12x1), AREAS(Jan:Mar!A1:B2) is 1 and
ISREF(Jan:Mar!A1) TRUE (Sangam #VALUE!/FALSE),
INDEX(Jan:Mar!A1:B2,1,1) is #REF!, OFFSET over 3D is
#VALUE!, SUM(INDIRECT("Jan:Mar!A1")) is 1101 (Sangam
#REF!), SUM(IF(TRUE,A1:B2)) is 10 and the union/3D IF
branches aggregate (Sangam #VALUE!, IF scalarised its
branch), typing SUM(A1~B2) is 5 (Sangam #VALUE!, only
import canonicalised ~), and Excel's unparenthesised
union name Jan!$A$1,Jan!$B$2 sums to 5 (Sangam
#VALUE!, and the name was dropped on XLSX/ODS export).
Whole-column/row 3D SUM(Jan:Mar!A:A) / SUM(Jan:Mar!1:1)
reads #NAME? in LibreOffice (it mangles the sheet
name); Excel calculates it and XLSX carries Excel's
spelling, so Sangam calculates it too (4404 / 3333
here) and ODS export writes the bounded rectangle
LibreOffice does calculate. Docs re-based to batches
1-104 / 43819186e / 1,010 MD. Tabs/journeys live
results are in P51B105-F.md.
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

_CELLS = {
    "A1": "1", "B1": "2", "A2": "3", "B2": "4",
    "D1": "10", "E1": "20", "D2": "30", "E2": "40",
    "H3": "=(A1,B2)", "H4": "=SUM((A1,B2)+1)",
    "H5": "=SUM(A1~B2)", "H6": "=A1~B2",
    "H7": "=Jan:Mar!A1", "H8": "=SUM(Jan:Mar!A:A)",
    "H9": "=SUM(Jan:Mar!1:1)",
    "H10": "=ROWS(Jan:Mar!A1:B2)",
    "H11": "=COLUMNS(Jan:Mar!A1:B2)",
    "H12": "=AREAS(Jan:Mar!A1:B2)",
    "H13": "=ISREF(Jan:Mar!A1)",
    "H14": "=INDEX(Jan:Mar!A1:B2,1,1)",
    "H15": "=OFFSET(Jan:Mar!A1,1,0)",
    "H16": "=SUM(IF(TRUE,A1:B2))",
    "H17": "=SUM(IF(TRUE,(A1,B2)))",
    "H18": "=SUM(IF(TRUE,Jan:Mar!A1))",
    "H19": "=SUM(Prices2)", "H20": "=Prices2",
    "H21": '=SUM(INDIRECT("Jan:Mar!A1"))',
    "H22": "=ROWS(ThreeD)", "H23": "=SUM(ThreeD)",
    "H24": "=Jan:Jan!A1", "H25": "=SUM(Jan:Jan!A1:B2)",
    "H26": "=-(A1,B2)", "H27": "=SUM(Jan:Mar!A:A,D1)",
    "H28": "=COUNT(Jan:Mar!A:A)",
    "H29": "=AVERAGE(Jan:Mar!A:A)",
    "H30": "=MAX(Jan:Mar!A:A)",
    "J3": "=IF(TRUE,SEQUENCE(3))",
    "J7": '=CELL("address",Jan:Mar!B2)',
    "J8": "=COLUMN(Jan:Mar!B2)",
}
_NAMES = [{"name": "Prices2", "ref": "Jan!$A$1,Jan!$B$2"},
          {"name": "ThreeD", "ref": "Jan:Mar!$A$1"}]
_EXPECTED = {
    "H3": "#VALUE!", "H4": "#VALUE!", "H5": 5,
    "H6": "#VALUE!", "H7": "#VALUE!", "H8": 4404,
    "H9": 3333, "H10": 6, "H11": 6, "H12": 1,
    "H13": True, "H14": "#REF!", "H15": "#VALUE!",
    "H16": 10, "H17": 5, "H18": 1101, "H19": 5,
    "H20": "#VALUE!", "H21": 1101, "H22": 3,
    "H23": 1101, "H24": 1, "H25": 10, "H26": "#VALUE!",
    "H27": 4414, "H28": 6, "H29": 734, "H30": 3000,
    "J3": 1, "J4": 2, "J5": 3, "J7": "$B$2", "J8": 2,
}


def _wb():
    from backend.spreadsheet import normalize_workbook
    def sheet(name, cells):
        return {"name": name, "cells": {
            ref: {"v": form} for ref, form in cells.items()}}
    return normalize_workbook(
        {"sangam_sheet": 1, "active": 0, "names": _NAMES,
         "sheets": [
             sheet("Jan", _CELLS),
             sheet("Feb", {"A1": "100", "B1": "200",
                           "A2": "300", "B2": "400"}),
             sheet("Mar", {"A1": "1000", "B1": "2000",
                           "A2": "3000", "B2": "4000"})]})


def test_union_3d_forms_calculate():
    from backend.spreadsheet import evaluate_workbook
    values = evaluate_workbook(_wb())[0]
    assert {ref: values.get(ref) for ref in _EXPECTED} \
        == _EXPECTED


def test_union_3d_xlsx_round_trip():
    from backend.spreadsheet import evaluate_workbook, export_xlsx, import_sheet_file
    data = export_xlsx(_wb())
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        sheet_xml = archive.read(
            "xl/worksheets/sheet1.xml").decode()
    # Typed ~ rides Excel's comma spelling in XLSX.
    assert "SUM((A1,B2))" in sheet_xml
    assert "SUM(A1~B2)" not in sheet_xml
    assert "SUM(Jan:Mar!A:A)" in sheet_xml
    back = import_sheet_file("s.xlsx", data)
    # The unparenthesised union name is carried, not
    # dropped as unreadable.
    assert {entry["name"] for entry in back["names"]} \
        == {"Prices2", "ThreeD"}
    values = evaluate_workbook(back)[0]
    assert {ref: values.get(ref) for ref in _EXPECTED} \
        == _EXPECTED


def test_union_3d_ods_round_trip():
    from backend.spreadsheet import evaluate_workbook, export_ods, import_sheet_file
    data = export_ods(_wb())[0]
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        content = archive.read("content.xml").decode()
    assert "SUM([.A1]~[.B2])" in content
    # Whole-column 3D as the bounded rectangle
    # LibreOffice calculates (verified by recalculation).
    assert "SUM([$Jan.A1:$Mar.A5000])" in content
    back = import_sheet_file("s.ods", data)
    assert {entry["name"] for entry in back["names"]} \
        == {"Prices2", "ThreeD"}
    values = evaluate_workbook(back)[0]
    assert {ref: values.get(ref) for ref in _EXPECTED} \
        == _EXPECTED


def test_js_grid_matches_union_3d_forms():
    def sheet(name, cells):
        return {"name": name, "cells": {
            ref: {"v": form} for ref, form in cells.items()}}
    workbook = {"sangam_sheet": 1, "names": _NAMES,
                "sheets": [
                    sheet("Jan", _CELLS),
                    sheet("Feb", {"A1": "100", "B1": "200",
                                  "A2": "300", "B2": "400"}),
                    sheet("Mar", {"A1": "1000", "B1": "2000",
                                  "A2": "3000",
                                  "B2": "4000"})]}
    script = """
import { evaluateWorkbook, parseWorkbook }
  from './mainfiles/frontend/js/features/create/spreadsheet_core.js';
const wb=parseWorkbook(""" + (json.dumps(json.dumps(workbook))) + """);
console.log(JSON.stringify(evaluateWorkbook(wb)[0]));
"""
    out = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        cwd=_ROOT, capture_output=True, text=True, timeout=30, check=False)
    assert out.returncode == 0, out.stderr
    vals = json.loads(out.stdout.strip().splitlines()[0])
    assert {ref: vals.get(ref) for ref in _EXPECTED} \
        == _EXPECTED


def test_docs_current_to_batch104():
    # Re-pinned to current truth (Y-known lane): the short
    # front-door docs no longer carry seam hashes or batch
    # counts (depth via links); dated seam history lives in
    # HANDOVER/ALL_GIVEN_LINKS and live state in
    # CURRENT_STATE. Same hashes/counts, fuller context.
    def read(rel):
        return (_ROOT / rel).read_text(encoding="utf-8")
    for rel in ("docs/planning/HANDOVER.md",
                "docs/planning/ALL_GIVEN_LINKS.md"):
        text = read(rel)
        assert "batch 104 seam was `43819186e`, 3,844 commits" \
            in text, rel
        assert "batch 103 seam was `44af66385`, 3,834 commits" \
            in text, rel  # batch-103 seam
        assert "batch 102 seam was `5d4e4e79c`, 3,826 commits" \
            in text, rel  # batch-102 seam
    handover = read("docs/planning/HANDOVER.md")
    assert "1–104 merged" in handover
    assert "1–103 merged" in handover
    assert "1–102 merged" in handover
    for rel in ("docs/README.md", "ARCHITECTURE.md",
                "docs/planning/CURRENT_STATE.md"):
        text = read(rel)
        assert "729 Implemented / 4 Partially / " \
            "0 Not implemented of 733" in text, rel
    readme = read("README.md")
    assert "729 Implemented / 4 Partially" in readme
    assert "0 Not implemented of 733" in readme
    assert "Phase 51 (perfect the existing app first) " \
        "is in progress" in readme
    assert "development-one" in readme
    assert "Not perfect yet" in readme
    assert "docs/planning/CURRENT_STATE.md" in readme
    assert "All 125 given entries" in readme
    arch = read("ARCHITECTURE.md")
    assert "Canonical freeze 2026-12-23" in arch
    assert "development-one` at `c3ba7a53" in arch
    # RAP-E: the count truth moved to AGENTS.md (125);
    # ARCHITECTURE no longer carries a stale 122 line.
    assert "125 numbered given entries" in read("AGENTS.md")
    index = read("docs/README.md")
    assert "planning/CURRENT_STATE.md" in index
    assert "planning/ALL_GIVEN_LINKS.md" in index
    assert "planning/FEATURE_TRACEABILITY.json" in index
    assert "Historical batch/phase records are history, " \
        "not current truth" in index
    assert "CURRENT_STATE wins" in index
    state = read("docs/planning/CURRENT_STATE.md")
    assert "development-one` — the working branch" in state
    assert "125 given entries" in state
    assert "454,508 / 455,000" in state
    assert "1,624 `tests/test_*.py` / 3,055 tracked files" \
        in state
    assert "No single green full-suite run exists yet" in state
    links = read("docs/planning/ALL_GIVEN_LINKS.md")
    nums = [int(n) for n in re.findall(r"^\|\s*(\d+)\s*\|",
                                       links, re.M)]
    assert nums == list(range(1, 126))
    assert "Grand total given: 125" in links
    assert "125 given =" in links
    rows = json.loads(read(
        "docs/planning/FEATURE_TRACEABILITY.json"))
    assert Counter(r["observed_status"] for r in rows) == {
        "Implemented": 729, "Partially implemented": 4}
