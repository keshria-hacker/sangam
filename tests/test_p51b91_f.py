"""P51B91-F features/documents + docs/structure + E2E.

DBCS, Excel's legacy name for JIS (half-width to full-width),
was #NAME? in both sheet engines while JIS worked. It now
answers exactly as JIS (Hindi text untouched, arity #VALUE!).
LibreOffice 24.2 reads bare DBCS as #NAME? (verified by
conversion), so XLSX/ODS export canonicalises DBCS to JIS,
which calculates in Excel and LibreOffice (verified).
KNOWN_FUNCTIONS 503 -> 504. Docs re-based to batches 1-90 /
5d52a232d / 943 MD, old pins kept as history. Tabs/journeys
live results are in docs/planning/phase51/P51B91-F.md.
"""
import io
import json
import os
import re
import subprocess
import sys
import zipfile
from pathlib import Path

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _wb(formula):
    from backend.spreadsheet import normalize_workbook
    return normalize_workbook({"sangam_sheet": 1, "active": 0,
        "sheets": [{"name": "Sheet1",
                    "cells": {"A1": {"v": formula}}}]})


def _val(formula):
    from backend.spreadsheet import evaluate_workbook
    return evaluate_workbook(_wb(formula))[0]["A1"]


def test_dbcs_is_jis():
    assert _val('=DBCS("AB 12")') == "ＡＢ １２"  # was #NAME?
    assert _val('=dbcs("ｱﾞ")') == _val('=JIS("ｱﾞ")')
    assert _val('=DBCS("राम")') == "राम"  # Hindi untouched
    assert _val('=DBCS("a\\b")') == "ａ￥ｂ"
    assert _val("=DBCS(5)") == "５"
    assert _val("=DBCS()") == "#VALUE!"
    assert _val('=DBCS("a","b")') == "#VALUE!"
    from backend.spreadsheet import KNOWN_FUNCTIONS
    assert len(KNOWN_FUNCTIONS) == 505  # +SINGLE P51B102-F
    assert "DBCS" in KNOWN_FUNCTIONS


def test_dbcs_export_canonicalises_to_jis():
    from backend.spreadsheet import export_ods, export_xlsx
    wb = _wb('=DBCS("AB 12")')
    for data in (export_xlsx(wb), export_ods(wb)[0]):
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            text = "".join(
                archive.read(name).decode("utf-8", "ignore")
                for name in archive.namelist()
                if name.endswith(".xml"))
        assert "JIS(" in text
        assert "DBCS(" not in text  # LO reads it #NAME?


def test_js_grid_matches_dbcs():
    script = """
import { evaluateWorkbook, parseWorkbook } from './mainfiles/frontend/js/features/create/spreadsheet_core.js';
const cells={A1:{v:'=DBCS("AB 12")'},A2:{v:'=DBCS("राम")'},
A3:{v:'=DBCS()'},A4:{v:'=JIS("AB 12")'}};
const wb=parseWorkbook(JSON.stringify(
  {sangam_sheet:1,sheets:[{name:'Sheet1',cells}]}));
console.log(JSON.stringify(evaluateWorkbook(wb)[0]));
"""
    out = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        cwd=_ROOT, capture_output=True, text=True, timeout=30, check=False)
    assert out.returncode == 0, out.stderr
    vals = json.loads(out.stdout.strip().splitlines()[-1])
    assert vals["A1"] == vals["A4"] == "ＡＢ １２"
    assert vals["A2"] == "राम" and vals["A3"] == "#VALUE!"


def test_docs_current_to_batch90():
    def read(rel):
        return (_ROOT / rel).read_text(encoding="utf-8")
    for rel in ("README.md", "docs/README.md",
                "docs/planning/HANDOVER.md", "ARCHITECTURE.md"):
        text = read(rel)
        assert "5d52a232d" in text, rel
        assert "ebcfc118a" in text, rel  # batch-88 seam, history
        assert "729" in text and "4 Partial" in text, rel
    assert "batches 1–90 merged" in read("README.md")
    assert "1,453 test" in read("README.md")  # b92-F re-base
    index = read("docs/README.md")
    assert "943 tracked" in index and "935 tracked" in index
    assert "832 → 838" in index  # b92-F: table moved on
    links = read("docs/planning/ALL_GIVEN_LINKS.md")
    nums = [int(n) for n in re.findall(r"^\|\s*(\d+)\s*\|",
                                       links, re.M)]
    assert nums == list(range(1, 123))
    assert "count stays 122" in links and "5d52a232d" in links
