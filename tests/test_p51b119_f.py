"""P51B119-F sheet plain re-probe + docs.

Re-probed first at base c5b8ae14f: damaged workbook JSON was
already refused plainly on create/update/export and damaged
.xlsx/.ods imports already refused (holds), but a binary file
renamed .csv imported with success (NUL/control bytes kept in
cells), a picture renamed .csv was refused with a misleading
"field may be too long", a bad cell name echoed the typed value
("Not a cell reference: 'SECRETXYZ'", no full stop, Python and
JS), sheet/workbook damage spoke "malformed" / "not a Sangam
spreadsheet workbook", CSV export of a missing sheet raised raw
IndexError (and a negative index silently exported the last
sheet), the import refusal hid the .tsv/.txt kinds it accepts,
and the sheet-import repeat-protection refusal spoke
"Idempotency key". Docs re-based to batches 1-118 / c5b8ae14f.
Tabs/journeys live results are in P51B119-F.md.
"""
import asyncio
import json
import os
import re
import sys
from collections import Counter
from pathlib import Path

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

_JARGON = ("SECRETXYZ", "Not a cell reference", "malformed",
           "not a Sangam spreadsheet workbook", "Idempotency",
           "field may be too long", "IndexError",
           "list index out of range")


def _plain(message):
    assert message and message.endswith("."), message
    for word in _JARGON:
        assert word not in message, (word, message)
    return message


def _wb(cells=None):
    from backend.spreadsheet import normalize_workbook

    return normalize_workbook(
        {"sangam_sheet": 1, "active": 0,
         "sheets": [{"name": "S",
                     "cells": cells or {"A1": {"v": "2"},
                                         "A2": {"v": "=A1*3"}}}]})


def test_sheet_plain_states_unit():  # noqa: PLR0912 — one branch per plain state
    from backend.spreadsheet import (
        SpreadsheetError,
        export_csv,
        fill_range,
        import_sheet_file,
        normalize_workbook,
        parse_ref,
        parse_workbook,
    )

    # Bad cell names plain, no echo (create/update/fill paths).
    for call in (lambda: parse_ref("SECRETXYZ"),
                 lambda: parse_ref(""),
                 lambda: normalize_workbook(
                     {"sangam_sheet": 1, "sheets": [
                         {"name": "S",
                          "cells": {"SECRETXYZ": {"v": "1"}}}]}),
                 lambda: fill_range(_wb(), 0, "SECRETXYZ", "A2")):
        try:
            call()
        except SpreadsheetError as exc:
            _plain(str(exc))
        else:  # pragma: no cover - bad cell name accepted
            raise AssertionError(call)
    assert parse_ref("B3") == (3, 2)
    # Damaged workbook / sheet shapes plain, no jargon.
    for call in (lambda: parse_workbook(
                     '{"sangam_sheet":99,"sheets":'
                     '[{"name":"S","cells":{}}]}'),
                 lambda: normalize_workbook(
                     {"sangam_sheet": 1, "sheets": ["SECRETXYZ"]}),
                 lambda: normalize_workbook(
                     {"sangam_sheet": 1, "sheets": [
                         {"name": "S", "cells": {},
                          "col_widths": "SECRETXYZ"}]})):
        try:
            call()
        except SpreadsheetError as exc:
            _plain(str(exc))
        else:  # pragma: no cover
            raise AssertionError(call)
    # Binary renamed .csv refused; real CSV (incl. UTF-16) imports.
    for blob in (b"\x00\x01\x02SECRETXYZ\xff\xfe",
                 b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDRSECRETXYZ",
                 b"a,b\n1,\x002"):
        try:
            import_sheet_file("x.csv", blob)
        except SpreadsheetError as exc:
            _plain(str(exc))
            assert "Nothing was imported." in str(exc)
        else:  # pragma: no cover - damaged CSV kept
            raise AssertionError(blob)
    real = import_sheet_file("x.csv", b"a,b\n1,2\n")
    assert real["sheets"][0]["cells"]["B2"] == {"v": "2"}
    utf16 = import_sheet_file("x.csv", "a,b\n1,2".encode("utf-16"))
    assert utf16["sheets"][0]["cells"]["B2"] == {"v": "2"}
    # Unknown kind names every accepted kind, plainly.
    try:
        import_sheet_file("x.numbers", b"garbage")
    except SpreadsheetError as exc:
        _plain(str(exc))
        for kind in (".csv", ".tsv", ".txt", ".xlsx", ".ods"):
            assert kind in str(exc)
    else:  # pragma: no cover
        raise AssertionError("unknown kind accepted")
    # CSV export: missing sheet plain, never raw/wrong-sheet.
    for idx in (9, -1):
        try:
            export_csv(_wb(), idx)
        except SpreadsheetError as exc:
            _plain(str(exc))
        else:  # pragma: no cover
            raise AssertionError(idx)
    assert export_csv(_wb(), 0) == b"2\r\n6\r\n"
    # JS mirror carries the same plain words, no echo template.
    js = (_ROOT / "mainfiles/frontend/js/features/create"
          / "spreadsheet_core.js").read_text(encoding="utf-8")
    assert "That cell name could not be read." in js
    assert "That workbook could not be read." in js
    for word in ("Not a cell reference",
                 "not a Sangam spreadsheet workbook"):
        assert word not in js


def test_sheet_api_plain_states(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import (
        Base,
        get_engine,
        reset_engine_for_testing,
    )
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/p51b119f.db")
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path / "up"))
    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path)
    reset_engine_for_testing()
    app = create_app()

    async def _create():
        async with get_engine().begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create())
    client = TestClient(app, raise_server_exceptions=False)
    data = client.post(
        "/api/auth/register",
        json={"username": "p51b119f_user",
              "password": "StrongPass123!"}).json()
    headers = {"Authorization": f"Bearer {data['access_token']}",
               "X-CSRF-Token": data["csrf_token"]}

    def refused(response, status=422):
        assert response.status_code == status, response.text
        _plain(response.json()["detail"])
        return response

    valid = json.dumps(
        {"sangam_sheet": 1, "active": 0,
         "sheets": [{"name": "S",
                     "cells": {"A1": {"v": "2"},
                               "A2": {"v": "=A1*3"}}}]})
    made = client.post("/api/artifacts", headers=headers, json={
        "title": "Valid sheet", "type": "sheet", "content": valid})
    assert made.status_code == 201, made.text
    aid = made.json()["id"]
    exported = client.post(f"/api/artifacts/{aid}/export",
                           headers=headers, json={"format": "csv"})
    assert exported.status_code == 200, exported.text
    assert exported.content == b"2\r\n6\r\n"

    # Damaged workbook refused on create/update/export (holds),
    # bad cell name without echo.
    bad_cell = json.dumps(
        {"sangam_sheet": 1,
         "sheets": [{"name": "S",
                     "cells": {"SECRETXYZ": {"v": "1"}}}]})
    for content in ('{"sangam_sheet":1,"sheets":[SECRETXYZ]}',
                    '{"sangam_sheet":1,"sheets":[]}',
                    bad_cell):
        refused(client.post("/api/artifacts", headers=headers, json={
            "title": "Bad sheet", "type": "sheet",
            "content": content}))
        refused(client.put(f"/api/artifacts/{aid}", headers=headers,
                           json={"content": content}))
        refused(client.post(f"/api/artifacts/{aid}/export",
                            headers=headers,
                            json={"format": "xlsx",
                                  "content": content}))
    # Damaged imports refused every kind; real CSV imports.
    for name, blob in (("x.xlsx", b"SECRETXYZ garbage"),
                       ("x.ods", b"SECRETXYZ garbage"),
                       ("x.csv", b"\x00\x01\x02SECRETXYZ\xff\xfe"),
                       ("x.csv", b""),
                       ("x.numbers", b"garbage")):
        refused(client.post(
            "/api/artifacts/import-sheet", headers=headers,
            files={"file": (name, blob, "application/octet-stream")}))
    kept = client.post(
        "/api/artifacts/import-sheet", headers=headers,
        files={"file": ("x.csv", b"a,b\n1,2\n", "text/csv")})
    assert kept.status_code == 201, kept.text
    # Repeat-protection refusal plain, no internal name.
    refused(client.post(
        "/api/artifacts/import-sheet",
        headers={**headers, "X-Idempotency-Key": "K" * 200},
        files={"file": ("x.csv", b"a,b\n1,2", "text/csv")}))


def test_docs_current_to_batch118():
    def read(rel):
        return (_ROOT / rel).read_text(encoding="utf-8")
    for rel in ("README.md", "docs/README.md",
                "docs/planning/HANDOVER.md", "ARCHITECTURE.md"):
        text = read(rel)
        assert "c5b8ae14f" in text, rel
        assert "d3df27855" in text, rel  # batch-117 seam, history
        assert "729" in text and "4 Partial" in text, rel
    assert "batches 1–118 merged" in read("README.md")
    assert "1,562" in read("README.md")
    assert "3,990 commits" in read("ARCHITECTURE.md")
    assert "450,245" in read("ARCHITECTURE.md")
    assert "4,755 B headroom" in read("ARCHITECTURE.md")
    index = read("docs/README.md")
    assert "1,083 tracked" in index and "1,077 tracked" in index
    assert "| `docs/planning/` | 1,016 |" in index
    assert "966 → 972" in index
    assert "961 → 966" in index
    links = read("docs/planning/ALL_GIVEN_LINKS.md")
    nums = [int(n) for n in re.findall(r"^\|\s*(\d+)\s*\|",
                                       links, re.M)]
    assert nums == list(range(1, 123))
    assert "count stays 122" in links
    assert "c5b8ae14f" in links
    assert "batches 19–126" in links
    rows = json.loads(read(
        "docs/planning/FEATURE_TRACEABILITY.json"))
    assert Counter(r["observed_status"] for r in rows) == {
        "Implemented": 729, "Partially implemented": 4}
