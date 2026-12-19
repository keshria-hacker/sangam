"""P10-SHEET: spreadsheet grid + formulas (no AI needed).

Workbook model, safe formula engine (no eval), formatting, CSV/XLSX
round-trip, structural edits with reference shifting, owner-scoped
persistence through the existing sheet artifact, and the grid UI.
"""
from __future__ import annotations

import io
import json
import os
import subprocess
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _wb(cells, name="Sheet1", **sheet_kw):
    from backend.spreadsheet import normalize_workbook
    return normalize_workbook({"sangam_sheet": 1, "active": 0, "sheets": [
        {"name": name, "cells": {k: (v if isinstance(v, dict) else {"v": v})
                                 for k, v in cells.items()}, **sheet_kw}]})


def _val(wb, ref, sheet=0):
    from backend.spreadsheet import evaluate_workbook
    return evaluate_workbook(wb)[sheet][ref]


# ------------------------------------------------------------- formula core
def test_arithmetic_precedence_and_refs():
    wb = _wb({"A1": "10", "A2": "4", "B1": "=A1+A2*2", "B2": "=(A1+A2)*2",
              "B3": "=A1/A2", "B4": "=2^3", "B5": "=-A2+1", "B6": "=50%",
              "B7": "=A1&\" items\"", "B8": "=A1>A2"})
    assert _val(wb, "B1") == 18
    assert _val(wb, "B2") == 28
    assert _val(wb, "B3") == 2.5
    assert _val(wb, "B4") == 8
    assert _val(wb, "B5") == -3
    assert _val(wb, "B6") == 0.5
    assert _val(wb, "B7") == "10 items"
    assert _val(wb, "B8") is True


def test_aggregate_and_logic_functions():
    wb = _wb({"A1": "10", "A2": "20", "A3": "text", "A4": "",
              "B1": "=SUM(A1:A4)", "B2": "=AVERAGE(A1:A2)", "B3": "=MIN(A1:A2)",
              "B4": "=MAX(A1:A2,5)", "B5": "=COUNT(A1:A4)", "B6": "=COUNTA(A1:A4)",
              "B7": "=IF(A1>5,\"big\",\"small\")", "B8": "=ROUND(2.567,2)",
              "B9": "=IFERROR(1/0,\"—\")", "B10": "=AND(A1>5,A2>5)",
              "B11": "=ABS(-3)+SQRT(16)", "B12": "=LEN(\"hello\")",
              "B13": "=UPPER(\"hi\")", "B14": "=SUM(A1:A2)*2"})
    assert [_val(wb, f"B{i}") for i in range(1, 15)] == [
        30, 15, 10, 20, 2, 3, "big", 2.57, "—", True, 7, 5, "HI", 60]


def test_errors_are_values_not_crashes():
    wb = _wb({"A1": "=1/0", "A2": "=B2", "B2": "=A2", "A3": "=NOPE(1)",
              "A4": "=1+", "A5": "=\"x\"+1", "A6": "=SUM(ZZZ9:ZZZ10)"})
    assert _val(wb, "A1") == "#DIV/0!"
    assert _val(wb, "A2") == "#CIRC!"
    assert _val(wb, "A3") == "#NAME?"
    assert str(_val(wb, "A4")).startswith("#")
    assert _val(wb, "A5") == "#VALUE!"


def test_no_eval_of_arbitrary_code():
    src = (_ROOT / "mainfiles/backend/spreadsheet.py").read_text(encoding="utf-8")
    assert "eval(" not in src and "exec(" not in src and "__import__" not in src
    wb = _wb({"A1": "=__import__('os')", "A2": "=open('x')"})
    assert str(_val(wb, "A1")).startswith("#")
    assert str(_val(wb, "A2")).startswith("#")


def test_cross_sheet_refs_and_multiple_sheets():
    from backend.spreadsheet import evaluate_workbook, normalize_workbook
    wb = normalize_workbook({"sangam_sheet": 1, "sheets": [
        {"name": "Costs", "cells": {"A1": {"v": "500"}, "A2": {"v": "200"}}},
        {"name": "Summary", "cells": {"A1": {"v": "=SUM(Costs!A1:A2)"},
                                      "A2": {"v": "=Costs!A1*2"}}}]})
    vals = evaluate_workbook(wb)
    assert vals[1]["A1"] == 700 and vals[1]["A2"] == 1000


def test_literal_types_and_dates():
    wb = _wb({"A1": "42", "A2": "3.5", "A3": "hello", "A4": "TRUE",
              "A5": "2026-12-13", "B1": "=A1+A2", "B2": "=YEAR(A5)",
              "B3": "=A5+1", "B4": "=DATE(2026,1,15)"})
    assert _val(wb, "A1") == 42 and _val(wb, "A3") == "hello"
    assert _val(wb, "A4") is True
    assert _val(wb, "B1") == 45.5
    assert _val(wb, "B2") == 2026
    assert str(_val(wb, "B3"))[:10] == "2026-12-14"
    assert str(_val(wb, "B4"))[:10] == "2026-01-15"


# ------------------------------------------------------------ model / legacy
def test_legacy_csv_content_opens_as_workbook():
    from backend.spreadsheet import evaluate_workbook, parse_workbook
    wb = parse_workbook("Item,Cost\nTrain,500\nHotel,2000\n")
    assert wb["sheets"][0]["cells"]["A1"]["v"] == "Item"
    assert evaluate_workbook(wb)[0]["B2"] == 500
    assert parse_workbook("")["sheets"][0]["name"] == "Sheet1"
    # quoted commas survive
    wb2 = parse_workbook('Name,Note\n"A, B","said ""hi"""\n')
    assert wb2["sheets"][0]["cells"]["A2"]["v"] == "A, B"


def test_workbook_round_trip_and_validation():
    import pytest
    from backend.spreadsheet import SpreadsheetError, parse_workbook, serialize_workbook
    wb = _wb({"A1": {"v": "=SUM(B1:B2)", "fmt": "currency"},
              "B1": "100", "B2": "50"}, col_widths={"A": 160})
    again = parse_workbook(serialize_workbook(wb))
    assert again == wb
    with pytest.raises(SpreadsheetError):
        parse_workbook('{"sangam_sheet": 1, "sheets": []}')
    with pytest.raises(SpreadsheetError):
        parse_workbook('{"sangam_sheet": 99, "sheets": [{"name":"S","cells":{}}]}')


def test_formatting_number_currency_percent_date():
    from backend.spreadsheet import format_value
    assert format_value(1234.5, "currency") == "₹1,234.50"
    assert format_value(1234.5, "number") == "1,234.50"
    assert format_value(0.25, "percent") == "25.00%"
    assert format_value("2026-12-13", "date") == "13 Dec 2026"
    assert format_value(42, "general") == "42"
    assert format_value("#DIV/0!", "currency") == "#DIV/0!"


# --------------------------------------------------------- structural edits
def test_insert_delete_row_col_shifts_refs():
    from backend.spreadsheet import delete_col, delete_row, insert_col, insert_row
    wb = _wb({"A1": "1", "A2": "2", "B1": "=SUM(A1:A2)", "C1": "=$A$1+A2"})
    wb2 = insert_row(wb, 0, 2)  # new row before row 2
    cells = wb2["sheets"][0]["cells"]
    assert cells["A3"]["v"] == "2"
    assert cells["B1"]["v"] == "=SUM(A1:A3)"
    assert cells["C1"]["v"] == "=$A$1+A3"
    wb3 = delete_row(wb, 0, 1)  # row 1's own cells go with it
    cells3 = wb3["sheets"][0]["cells"]
    assert cells3["A1"]["v"] == "2" and "B1" not in cells3
    wb3b = delete_row(_wb({"A1": "1", "A2": "2", "B3": "=A1+A2"}), 0, 1)
    assert "#REF!" in wb3b["sheets"][0]["cells"]["B2"]["v"]
    wb4 = insert_col(wb, 0, 1)  # before column A
    assert wb4["sheets"][0]["cells"]["C1"]["v"] == "=SUM(B1:B2)"
    wb5 = delete_col(wb, 0, 2)  # delete column B (the SUM cell); C shifts in
    assert wb5["sheets"][0]["cells"]["B1"]["v"] == "=$A$1+A2"
    assert "C1" not in wb5["sheets"][0]["cells"]


def test_fill_down_and_right_adjust_relative_refs():
    from backend.spreadsheet import fill_range
    wb = _wb({"A1": "10", "A2": "20", "A3": "30", "B1": "=A1*2"})
    wb2 = fill_range(wb, 0, "B1", "B1:B3")
    cells = wb2["sheets"][0]["cells"]
    assert cells["B2"]["v"] == "=A2*2" and cells["B3"]["v"] == "=A3*2"
    wb3 = _wb({"B1": "=$A1+A$1", "A1": "5"})
    wb4 = fill_range(wb3, 0, "B1", "B1:D1")
    assert wb4["sheets"][0]["cells"]["D1"]["v"] == "=$A1+C$1"


# ------------------------------------------------------------- import/export
def test_csv_export_uses_computed_values_and_import_round_trip():
    from backend.spreadsheet import evaluate_workbook, export_csv, import_csv, parse_workbook
    wb = _wb({"A1": "Item", "B1": "Cost", "A2": "Train", "B2": "500",
              "A3": "Total", "B3": "=SUM(B2:B2)"})
    data = export_csv(wb).decode()
    assert "Train,500" in data and "Total,500" in data
    assert "=SUM" not in data
    wb2 = import_csv(data.encode(), "Costs")
    assert evaluate_workbook(wb2)[0]["B3"] == 500
    assert parse_workbook(data)["sheets"][0]["cells"]["A2"]["v"] == "Train"


def test_xlsx_round_trip_formulas_formats_widths_sheets():
    from backend.spreadsheet import evaluate_workbook, export_xlsx, import_xlsx, normalize_workbook
    wb = normalize_workbook({"sangam_sheet": 1, "sheets": [
        {"name": "Costs", "col_widths": {"A": 180},
         "cells": {"A1": {"v": "Train"}, "B1": {"v": "500", "fmt": "currency"},
                   "B2": {"v": "=B1*2", "fmt": "currency"},
                   "C1": {"v": "2026-12-13", "fmt": "date"}}},
        {"name": "Notes", "cells": {"A1": {"v": "hello"}}}]})
    data = export_xlsx(wb)
    assert data[:2] == b"PK"
    # openpyxl sees a real formula, not a baked value
    from openpyxl import load_workbook
    raw = load_workbook(io.BytesIO(data))
    assert raw["Costs"]["B2"].value == "=B1*2"
    assert raw.sheetnames == ["Costs", "Notes"]
    back = import_xlsx(data)
    assert [s["name"] for s in back["sheets"]] == ["Costs", "Notes"]
    assert back["sheets"][0]["cells"]["B2"]["v"] == "=B1*2"
    assert back["sheets"][0]["cells"]["B1"]["fmt"] == "currency"
    assert evaluate_workbook(back)[0]["B2"] == 1000
    assert back["sheets"][0]["col_widths"]["A"] >= 150


def test_document_export_sheet_workbook_xlsx_csv():
    from backend.document_export import export_document
    from backend.spreadsheet import serialize_workbook
    content = serialize_workbook(_wb(
        {"A1": "Item", "B1": "Cost", "A2": "Train", "B2": "500",
         "B3": "=SUM(B2:B2)"}))
    xlsx = export_document("Costs", content, "sheet", "xlsx")
    assert xlsx.data[:2] == b"PK"
    from openpyxl import load_workbook
    ws = load_workbook(io.BytesIO(xlsx.data)).active
    assert ws["B3"].value == "=SUM(B2:B2)"
    csv_out = export_document("Costs", content, "sheet", "csv")
    assert b"Train,500" in csv_out.data and b"=SUM" not in csv_out.data
    html = export_document("Costs", content, "sheet", "html")
    assert b"Train" in html.data and b"sangam_sheet" not in html.data


# ------------------------------------------------------------------- routes
def test_sheet_import_route_owner_scoped(tmp_path, monkeypatch):
    """Import creates a sheet artifact for the caller only; the other
    account gets the not-found answer; bad files are refused plainly.
    Save/load round-trips through the versioned artifact endpoints."""
    import asyncio
    import importlib

    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from backend.spreadsheet import export_xlsx
    from fastapi.testclient import TestClient

    os.environ["CHROMA_DB_PATH"] = str(tmp_path / "chroma")
    import backend.rag as rag_mod
    importlib.reload(rag_mod)
    rag_mod._client = None
    rag_mod._collection = None
    from backend import memory as memory_mod
    memory_mod.reset_memory_for_testing()
    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path / 'test.db'}")
    monkeypatch.setattr(settings, "UPLOAD_DIR", tmp_path / "uploads")
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    client = TestClient(create_app())

    def headers(username):
        r = client.post("/api/auth/register",
                        json={"username": username, "password": "StrongPass123!"})
        assert r.status_code == 201, r.text
        data = r.json()
        return {"Authorization": f"Bearer {data['access_token']}",
                "X-CSRF-Token": data["csrf_token"]}

    alice = headers("sheet-alice")
    # Registration creates only the first account; seed Bob, then log in.
    import secrets as _secrets

    from backend.auth import _hash_password
    from backend.database import AsyncSessionLocal
    from backend.models import User

    async def _seed_bob():
        async with AsyncSessionLocal() as db:
            salt = _secrets.token_hex(16)
            db.add(User(username="sheet-bob", password_salt=salt,
                        password_hash=_hash_password("StrongPass123!", salt)))
            await db.commit()

    asyncio.run(_seed_bob())
    bob_client = TestClient(client.app)
    bob_client.__enter__()
    login = bob_client.post("/api/auth/login", json={
        "username": "sheet-bob", "password": "StrongPass123!"})
    assert login.status_code == 200, login.text
    bob = {"Authorization": f"Bearer {login.json()['access_token']}",
           "X-CSRF-Token": login.json()["csrf_token"]}
    data = export_xlsx(_wb({"A1": "Item", "B1": "500", "B2": "=B1*2"}))
    r = client.post("/api/artifacts/import-sheet", headers=alice,
                    files={"file": ("Costs.xlsx", data,
                                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")})
    assert r.status_code == 201, r.text
    art_id = r.json()["id"]
    assert r.json()["title"] == "Costs"

    got = client.get(f"/api/artifacts/{art_id}", headers=alice)
    assert got.status_code == 200 and "=B1*2" in got.json()["content"]
    assert bob_client.get(f"/api/artifacts/{art_id}", headers=bob).status_code == 404

    # CSV import + export round-trip through the routes.
    r = client.post("/api/artifacts/import-sheet", headers=alice,
                    files={"file": ("budget.csv", b"Item,Cost\nTrain,500\n", "text/csv")})
    assert r.status_code == 201, r.text
    csv_id = r.json()["id"]
    out = client.post(f"/api/artifacts/{csv_id}/export", headers=alice,
                      json={"format": "xlsx"})
    assert out.status_code == 200 and out.content[:2] == b"PK"
    assert bob_client.post(f"/api/artifacts/{csv_id}/export", headers=bob,
                       json={"format": "xlsx"}).status_code == 404

    bad = client.post("/api/artifacts/import-sheet", headers=alice,
                      files={"file": ("notes.exe", b"MZ....", "application/octet-stream")})
    assert bad.status_code == 422
    unauth = client.post("/api/artifacts/import-sheet",
                         files={"file": ("x.csv", b"a,b\n", "text/csv")})
    assert unauth.status_code in (401, 403)


# ------------------------------------------------------------------ frontend
def test_frontend_grid_surface():
    js = _ROOT / "mainfiles/frontend/js/features/create"
    grid = (js / "spreadsheet.js").read_text(encoding="utf-8")
    core = (js / "spreadsheet_core.js").read_text(encoding="utf-8")
    hub = (js / "hub.js").read_text(encoding="utf-8")
    for needle in ("Formula", "Insert row", "Delete row", "Insert column",
                   "Delete column", "Fill down", "Import CSV, Excel or ODS",
                   "Add sheet", "Currency", "Percent"):
        assert needle in grid, needle
    assert "mountSpreadsheet" in hub
    assert "eval(" not in core and "Function(" not in core
    css = ((_ROOT / "mainfiles/frontend/css/style.css").read_text(encoding="utf-8")
           + (_ROOT / "mainfiles/frontend/css/surfaces.css").read_text(encoding="utf-8"))
    assert ".sheet-grid" in css and ".sheet-cell" in css


def test_js_core_matches_python_engine():
    """The browser engine and the Python engine agree on shared cases."""
    script = """
import { evaluateWorkbook, parseWorkbook } from './mainfiles/frontend/js/features/create/spreadsheet_core.js';
const wb = parseWorkbook(JSON.stringify({sangam_sheet:1,sheets:[{name:'Sheet1',cells:{
  A1:{v:'10'},A2:{v:'20'},B1:{v:'=SUM(A1:A2)'},B2:{v:'=IF(A1>5,"big","small")'},
  B3:{v:'=1/0'},B4:{v:'=A1&A2'},B5:{v:'=ROUND(2.567,2)'}}}]}));
console.log(JSON.stringify(evaluateWorkbook(wb)[0]));
"""
    out = subprocess.run(["node", "--input-type=module", "-e", script], check=False,
                         cwd=_ROOT, capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    vals = json.loads(out.stdout.strip().splitlines()[-1])
    assert vals["B1"] == 30 and vals["B2"] == "big"
    assert vals["B3"] == "#DIV/0!" and vals["B4"] == "1020"
    assert vals["B5"] == 2.57
