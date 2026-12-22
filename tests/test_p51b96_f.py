"""P51B96-F features/documents + docs/structure + tabs/journeys.

3D references were broken: SUM(Jan:Mar!A1) read #REF!
(Jan is three letters, so the whole-column check claimed
it), SUM('Jan:Mar'!A1) read #REF!, and the ODS-import form
SUM(Jan!A1:Mar!B2) silently dropped the second sheet,
reading only Jan. LibreOffice-verified: SUM(Jan:Mar!A1)
1101, SUM(Jan:Mar!A1:B2) 1170, COUNT 9, AVERAGE 367,
reversed Mar:Jan the same, ODS [$Jan.A1:$Mar.B2] /
[$Jan.A1:Mar.B2]. Backend + JS mirror + XLSX/ODS
round-trip now agree. Docs re-based to batches 1-95 /
94b454ebd / 968 MD. Tabs/journeys live results are in
P51B96-F.md.
"""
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


def _wb():
    from backend.spreadsheet import normalize_workbook
    return normalize_workbook({"sangam_sheet": 1, "active": 3,
        "sheets": [
            {"name": "Jan", "cells": {
                "A1": {"v": 1}, "A2": {"v": 2},
                "B2": {"v": 10}}},
            {"name": "Feb", "cells": {
                "A1": {"v": 100}, "A2": {"v": 3},
                "B2": {"v": 20}}},
            {"name": "Mar", "cells": {
                "A1": {"v": 1000}, "A2": {"v": 4},
                "B2": {"v": 30}}},
            {"name": "Total", "cells": {
                "A1": {"v": "=SUM(Jan:Mar!A1)"},
                "A2": {"v": "=SUM(Jan:Mar!A1:B2)"},
                "A3": {"v": "=SUM(Jan!A1:Mar!B2)"},
                "A4": {"v": "=SUM(Mar:Jan!A1)"},
                "A5": {"v": "=COUNT(Jan:Mar!A1:B2)"},
                "A6": {"v": "=AVERAGE(Jan:Mar!A1)"},
                "A7": {"v": "=SUM('Jan:Mar'!A1)"},
                "A8": {"v": "=COUNTA(Jan:Mar!A1:B2)"},
                "A9": {"v": "=SUM(Jan:Nope!A1)"},
                "A10": {"v": "=SUM(Jan:Jan!A1:B2)"}}}]})


_EXPECTED = {"A1": 1101, "A2": 1170, "A3": 1170, "A4": 1101,
             "A5": 9, "A6": 367.0, "A7": 1101, "A8": 9,
             "A9": "#REF!", "A10": 13}


def test_3d_reference_forms_calculate():
    from backend.spreadsheet import evaluate_workbook
    assert evaluate_workbook(_wb())[3] == _EXPECTED


def test_3d_ods_spellings_both_ways():
    from backend.document import odf_formula_to_excel
    from backend.spreadsheet import excel_formula_to_odf
    # LibreOffice's own ODS spellings (verified).
    assert odf_formula_to_excel(
        "of:=SUM([$Jan.A1:$Mar.B2])") == "=SUM(Jan!A1:Mar!B2)"
    assert odf_formula_to_excel(
        "of:=SUM([$Jan.A1:Mar.B2])") == "=SUM(Jan!A1:Mar!B2)"
    assert excel_formula_to_odf("=SUM(Jan:Mar!A1:B2)") == \
        "of:=SUM([$Jan.A1:$Mar.B2])"
    assert excel_formula_to_odf(
        "=SUM('My Sheet:Other Sheet'!A1)") == \
        "of:=SUM([$'My Sheet'.A1:$'Other Sheet'.A1])"
    assert odf_formula_to_excel(
        "of:=SUM([$'My Sheet'.A1:$'Other Sheet'.A1])") == \
        "=SUM('My Sheet'!A1:'Other Sheet'!A1)"


def test_3d_ods_xlsx_round_trip():
    from backend.spreadsheet import (evaluate_workbook,
                                     export_ods, export_xlsx,
                                     import_sheet_file)
    ods = import_sheet_file("s.ods", export_ods(_wb())[0])
    assert evaluate_workbook(ods)[3] == _EXPECTED
    xlsx = import_sheet_file("s.xlsx", export_xlsx(_wb()))
    assert evaluate_workbook(xlsx)[3] == _EXPECTED
    assert xlsx["sheets"][3]["cells"]["A1"]["v"] == \
        "=SUM(Jan:Mar!A1)"


def test_js_grid_matches_3d():
    script = """
import { evaluateWorkbook, parseWorkbook }
  from './mainfiles/frontend/js/features/create/spreadsheet_core.js';
const wb=parseWorkbook(JSON.stringify({sangam_sheet:1,sheets:[
{name:'Jan',cells:{A1:{v:'1'},A2:{v:'2'},B2:{v:'10'}}},
{name:'Feb',cells:{A1:{v:'100'},A2:{v:'3'},B2:{v:'20'}}},
{name:'Mar',cells:{A1:{v:'1000'},A2:{v:'4'},B2:{v:'30'}}},
{name:'Total',cells:{A1:{v:'=SUM(Jan:Mar!A1)'},
A2:{v:'=SUM(Jan:Mar!A1:B2)'},A3:{v:'=SUM(Jan!A1:Mar!B2)'},
A4:{v:'=SUM(Mar:Jan!A1)'},A5:{v:'=COUNT(Jan:Mar!A1:B2)'},
A6:{v:'=AVERAGE(Jan:Mar!A1)'},A7:{v:"=SUM('Jan:Mar'!A1)"},
A8:{v:'=COUNTA(Jan:Mar!A1:B2)'},
A9:{v:'=SUM(Jan:Nope!A1)'},A10:{v:'=SUM(Jan:Jan!A1:B2)'}}}]}));
console.log(JSON.stringify(evaluateWorkbook(wb)[3]));
"""
    out = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        cwd=_ROOT, capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    vals = json.loads(out.stdout.strip().splitlines()[0])
    assert vals == {**_EXPECTED, "A6": 367}


def test_docs_current_to_batch95():
    def read(rel):
        return (_ROOT / rel).read_text(encoding="utf-8")
    for rel in ("README.md", "docs/README.md",
                "docs/planning/HANDOVER.md", "ARCHITECTURE.md"):
        text = read(rel)
        assert "94b454ebd" in text, rel
        assert "682ce6525" in text, rel  # batch-94 seam, history
        assert "729" in text and "4 Partial" in text, rel
    assert "batches 1–95 merged" in read("README.md")
    assert "1,468 test" in read("README.md")
    assert "3,760 commits" in read("ARCHITECTURE.md")
    index = read("docs/README.md")
    assert "968 tracked" in index and "963 tracked" in index
    assert "planning 857 → 864" in index  # b98-F table row
    links = read("docs/planning/ALL_GIVEN_LINKS.md")
    nums = [int(n) for n in re.findall(r"^\|\s*(\d+)\s*\|",
                                       links, re.M)]
    assert nums == list(range(1, 123))
    assert "count stays 122" in links and "94b454ebd" in links
    rows = json.loads(read(
        "docs/planning/FEATURE_TRACEABILITY.json"))
    assert Counter(r["observed_status"] for r in rows) == {
        "Implemented": 729, "Partially implemented": 4}
