"""P51B104-F features/documents + docs/structure + tabs/journeys.

Structured table references were not modelled at all: the
Excel table itself was dropped on XLSX import, so every
Sales[Qty] / Sales[@Qty] / Sales[#Totals] read #VALUE!
(and bare Sales #NAME?). Probed first in LibreOffice 24.2
with a real Excel table (Sales A1:C5, totals row): LO
calculates Sales[Qty], [#Data]/[#All]/[#Headers]/
[#Totals], [[Qty]:[Unit Price]], [[#Data],[Qty]] and
INDEX(Sales[Qty],2), but @ this-row forms read
Err:507/#NAME? there and bare Sales reads the whole
table incl. totals (SUM 40.67, ROWS 5) where Excel's
bare name is the data body (26, ROWS 3) — Excel wins.
LO's ODS save converts structured refs to plain ranges
and the table to a database range, and structured
formulas inside ODS read Err:508 there, so Sangam's ODS
export writes plain ranges (@ resolved to this row)
plus the database range, exactly LO's shape. Docs
re-based to batches 1-103 / 44af66385 / 1,005 MD.
Tabs/journeys live results are in P51B104-F.md.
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
    "A1": "Item", "B1": "Qty", "C1": "Unit Price",
    "A2": "apple", "B2": "2", "C2": "10",
    "A3": "pear", "B3": "3", "C3": "5",
    "A4": "fig", "B4": "4", "C4": "2",
    "A5": "Total",
    "B5": "=SUBTOTAL(109,Sales[Qty])",
    "C5": "=SUBTOTAL(101,Sales[Unit Price])",
    "D2": "=Sales[@Qty]*Sales[@[Unit Price]]",
    "D3": "=Sales[[#This Row],[Qty]]*2",
    "D4": "=SUM(Sales[@])",
    "E1": "=SUM(Sales[Qty])", "E2": "=SUM(Sales)",
    "E3": "=ROWS(Sales)", "E4": "=SUM(Sales[#All])",
    "E5": "=SUM(Sales[#Totals])",
    "E6": "=SUM(Sales[#Headers])",
    "E7": "=Sales[@Qty]",
    "E8": "=SUM(Sales[[Qty]:[Unit Price]])",
    "E9": "=SUM(Sales[[#Data],[Qty]])",
    "E10": "=Sales[[#Totals],[Qty]]",
    "E11": "=Sales[[#Headers],[Qty]]",
    "E12": "=SUM(Sales[Nope])",
    "E13": "=SUM(Nope[Qty])",
    "E14": "=INDEX(Sales[Qty],2)",
    "E15": "=SUM(Sales[[#All],[Qty]])",
    "E16": "=ISREF(Sales[Qty])",
    "E17": '=CELL("address",Sales[Qty])',
    "E18": '=SUM(INDIRECT("Sales[Qty]"))',
    "E19": "=ROWS(Sales[#All])",
    "F2": "=SUM(Sales[@Qty]:Sales[@[Unit Price]])",
    "F3": "=SUM(Sales[Qty] B3:B4)",
    "G1": "=SUM(QtyTotal)",
}
_TABLES = [{"name": "Sales", "sheet": "Sheet1",
            "ref": "A1:C5", "totals": True}]
_NAMES = [{"name": "QtyTotal", "ref": "SUM(Sales[Qty])"}]
_EXPECTED = {
    "A1": "Item", "B1": "Qty", "C1": "Unit Price",
    "A2": "apple", "B2": 2, "C2": 10,
    "A3": "pear", "B3": 3, "C3": 5,
    "A4": "fig", "B4": 4, "C4": 2, "A5": "Total",
    "B5": 9, "C5": 17 / 3, "D2": 20, "D3": 6, "D4": 6,
    "E1": 9, "E2": 26, "E3": 3, "E4": 26 + 9 + 17 / 3,
    "E5": 9 + 17 / 3, "E6": 0, "E7": "#VALUE!",
    "E8": 26, "E9": 9, "E10": 9, "E11": "Qty",
    "E12": "#REF!", "E13": "#REF!", "E14": 3,
    "E15": 18, "E16": True, "E17": "$B$2", "E18": 9,
    "E19": 5, "F2": 12, "F3": 7, "G1": 9,
}


def _wb():
    from backend.spreadsheet import normalize_workbook
    return normalize_workbook(
        {"sangam_sheet": 1, "active": 0, "tables": _TABLES,
         "names": _NAMES,
         "sheets": [{"name": "Sheet1", "cells": {
             ref: {"v": form}
             for ref, form in _CELLS.items()}}]})


def test_structured_refs_calculate():
    from backend.spreadsheet import evaluate_workbook
    wb = _wb()
    assert wb["tables"] == [{
        "name": "Sales", "sheet": "Sheet1", "ref": "A1:C5",
        "columns": ["Item", "Qty", "Unit Price"],
        "totals": True}]
    assert evaluate_workbook(wb)[0] == _EXPECTED


def test_excel_table_xlsx_import_and_export():
    from backend.spreadsheet import evaluate_workbook, export_xlsx, import_sheet_file

    # An XLSX as Excel writes it: tableParts + xl/tables.
    from openpyxl import Workbook
    from openpyxl.worksheet.table import Table, TableColumn, TableStyleInfo
    book = Workbook()
    sheet = book.active
    sheet.title = "Sheet1"
    for ref, form in _CELLS.items():
        sheet[ref] = form
    table = Table(displayName="Sales", ref="A1:C5")
    table.totalsRowCount = 1
    table.tableColumns = [
        TableColumn(id=1, name="Item",
                    totalsRowLabel="Total"),
        TableColumn(id=2, name="Qty",
                    totalsRowFunction="sum"),
        TableColumn(id=3, name="Unit Price",
                    totalsRowFunction="average")]
    table.tableStyleInfo = TableStyleInfo(
        name="TableStyleMedium9", showRowStripes=True)
    sheet.add_table(table)
    buf = io.BytesIO()
    book.save(buf)
    wb = import_sheet_file("excel.xlsx", buf.getvalue())
    assert wb["tables"][0]["name"] == "Sales"
    assert wb["tables"][0]["totals"] is True
    values = evaluate_workbook(wb)[0]
    assert values["E1"] == 9 and values["D2"] == 20
    assert values["B5"] == 9
    # Sangam's XLSX export carries the table itself, so
    # Excel/LibreOffice can calculate the references.
    data = export_xlsx(_wb())
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        names = archive.namelist()
        table_xml = archive.read(
            "xl/tables/table1.xml").decode()
        sheet_xml = archive.read(
            "xl/worksheets/sheet1.xml").decode()
    assert "xl/tables/table1.xml" in names
    assert 'displayName="Sales"' in table_xml
    assert 'ref="A1:C5"' in table_xml
    assert 'totalsRowCount="1"' in table_xml
    assert "SUM(Sales[Qty])" in sheet_xml
    back = import_sheet_file("s.xlsx", data)
    assert back["tables"] == _wb()["tables"]
    assert evaluate_workbook(back)[0] == _EXPECTED


def test_table_ods_round_trip_plain_ranges():
    from backend.spreadsheet import evaluate_workbook, export_ods, import_sheet_file
    data = export_ods(_wb())[0]
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        content = archive.read("content.xml").decode()
    # ODS: database range for the table, plain ranges for
    # the formulas (LibreOffice's own ODS shape; a
    # structured formula there reads Err:508 in LO).
    assert 'table:name="Sales"' in content
    assert "database-range" in content
    assert "Sales[Qty]" not in content
    assert "SUM([Sheet1.$B$2:Sheet1.$B$4])" in content
    back = import_sheet_file("s.ods", data)
    assert back["tables"][0]["name"] == "Sales"
    assert back["tables"][0]["ref"] == "A1:C5"
    # Totals flag is not distinguished in ODS database
    # ranges; values still round-trip via plain ranges.
    assert evaluate_workbook(back)[0] == _EXPECTED
    # A LibreOffice ODS save: structured refs already
    # plain, table as database range, bare Sales kept.
    assert back["sheets"][0]["cells"]["E1"]["v"] == \
        "=SUM(Sheet1!$B$2:Sheet1!$B$4)"


def test_js_grid_matches_structured_refs():
    script = """
import { evaluateWorkbook, parseWorkbook }
  from './mainfiles/frontend/js/features/create/spreadsheet_core.js';
const cells={};
for (const [ref, form] of Object.entries(""" + (json.dumps(_CELLS)) + """)) {
  cells[ref]={v:String(form)};
}
const wb=parseWorkbook(JSON.stringify({sangam_sheet:1,
tables:""" + (json.dumps(_TABLES)) + """,names:""" + (json.dumps(_NAMES)) + """,
sheets:[{name:'Sheet1',cells}]}));
console.log(JSON.stringify(evaluateWorkbook(wb)[0]));
"""
    out = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        cwd=_ROOT, capture_output=True, text=True, timeout=30, check=False)
    assert out.returncode == 0, out.stderr
    vals = json.loads(out.stdout.strip().splitlines()[0])
    assert vals == _EXPECTED


def test_docs_current_to_batch103():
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
        assert "batch 103 seam was `44af66385`, 3,834 commits" \
            in text, rel
        assert "batch 102 seam was `5d4e4e79c`, 3,826 commits" \
            in text, rel  # batch-102 seam
        assert "batch 101 seam was `80409d213`, 3,818 commits" \
            in text, rel  # batch-101 seam
    handover = read("docs/planning/HANDOVER.md")
    assert "1–103 merged" in handover
    assert "1–102 merged" in handover
    assert "1–101 merged" in handover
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
