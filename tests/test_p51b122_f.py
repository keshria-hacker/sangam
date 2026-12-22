"""P51B122-F sheet plain re-probe deeper + docs.

Re-probed first at base ea1e623db: damaged workbook JSON,
damaged .xlsx/.ods, binary CSV, huge sheets/cells/formulas/
imports and formula errors (#DIV/0!/#NAME?/#VALUE!/#REF!/
#NUM!/#N/A/#CIRC!/#SPILL!) were already refused or coded
plainly with no echo (holds), and valid shapes passed
unchanged. But a lone surrogate kept anywhere in a workbook
(cell, note, link, sheet name, chart title, rule value)
saved with success and then CSV/XLSX/ODS export crashed raw
(UnicodeEncodeError); a damaged cell shape (dict/list value,
JSON NaN/Infinity) was stringified into the cell as a Python
repr; and wrong Python types at the sheet entry points
(parse/import/structural/chart) crashed raw. Docs re-based
to batches 1-121 / ea1e623db. Tabs/journeys live results
are in P51B122-F.md.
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

_JARGON = ("SECRETXYZ", "UnicodeEncodeError", "AttributeError",
           "TypeError", "surrogates not allowed",
           "codec can't encode", "[object Object]")


def _plain(message):
    assert message and message.endswith("."), message
    for word in _JARGON:
        assert word not in message, (word, message)
    return message


def _wb(cells, **sheet_kw):
    sheet = {"name": "Sheet1", "cells": cells}
    sheet.update(sheet_kw)
    return {"sangam_sheet": 1, "sheets": [sheet]}


def test_sheet_plain_states_unit():
    from backend.spreadsheet import (
        SpreadsheetError,
        chart_data,
        evaluate_workbook,
        export_csv,
        export_ods,
        export_xlsx,
        import_csv,
        import_ods,
        import_sheet_file,
        import_xlsx,
        insert_row,
        is_workbook_content,
        normalize_workbook,
        parse_ref,
        parse_workbook,
        serialize_workbook,
    )

    def refused(call):
        try:
            call()
        except SpreadsheetError as exc:
            return _plain(str(exc))
        raise AssertionError(call)  # pragma: no cover - accepted

    sur = "a\ud800SECRETXYZ"
    # Damaged characters refused plainly at save/evaluate/
    # every export, wherever they are kept; fields the
    # cleaners already drop (a bad filter/name/format) stay
    # dropped, not refused.
    damaged = [
        _wb({"A1": {"v": sur}}),
        _wb({"A1": {"v": "x", "note": sur}}),
        _wb({"A1": {"v": "x",
                    "link": "https://example.com/" + sur}}),
        {"sangam_sheet": 1, "sheets": [
            {"name": sur, "cells": {"A1": {"v": "x"}}}]},
        _wb({"A1": {"v": "1"}}, charts=[
            {"kind": "bar", "range": "A1:A1", "title": sur}]),
        _wb({"A1": {"v": "x"}}, validations=[
            {"range": "A1", "kind": "list", "values": [sur]}]),
        _wb({"A1": {"v": '="' + sur + '"'}}),
    ]
    for book in damaged:
        refused(lambda book=book: normalize_workbook(book))
        refused(lambda book=book: serialize_workbook(book))
        refused(lambda book=book: evaluate_workbook(book))
        refused(lambda book=book: export_csv(book))
        refused(lambda book=book: export_xlsx(book))
        refused(lambda book=book: export_ods(book))
    refused(lambda: parse_workbook(json.dumps(damaged[0])))
    dropped = normalize_workbook(_wb(
        {"A1": {"v": "x", "fmt": sur}},
        filter=[{"col": 1, "contains": sur}]))
    assert export_csv(dropped) == b"x\r\n"
    # Damaged cell shapes refused plainly, never stringified;
    # text, finite numbers and TRUE/FALSE keep working.
    for value in ({"x": "SECRETXYZ"}, ["SECRETXYZ"],
                  float("inf"), float("nan")):
        refused(lambda value=value: normalize_workbook(
            _wb({"A1": {"v": value}})))
    refused(lambda: parse_workbook(
        '{"sangam_sheet":1,"sheets":[{"name":"S",'
        '"cells":{"A1":{"v":NaN}}}]}'))
    kept = normalize_workbook(_wb({
        "A1": {"v": 2}, "A2": {"v": True}, "A3": {"v": 1.5},
        "B1": {"v": "=A1*3"}}))
    cells = kept["sheets"][0]["cells"]
    assert cells["A1"]["v"] == "2"
    assert cells["A2"]["v"] == "TRUE"
    assert export_csv(kept) == b"2,6\r\nTRUE,\r\n1.5,\r\n"
    # Huge already plain (holds): sheets, cells, formula,
    # cell text, import size/rows/columns, result caps.
    refused(lambda: normalize_workbook({"sangam_sheet": 1,
        "sheets": [{"name": f"S{i}", "cells": {}}
                   for i in range(21)]}))
    refused(lambda: normalize_workbook(
        _wb({"A1": {"v": "=" + "1+" * 600 + "1"}})))
    refused(lambda: normalize_workbook(
        _wb({"A1": {"v": "x" * 32_768}})))
    refused(lambda: import_csv(b"a," * 3_000_000))
    refused(lambda: import_csv(b"x\n" * 20_000))
    # Formula errors are codes, never exceptions, never echo.
    for formula, code in (
            ("=1/0", "#DIV/0!"), ("=SECRETXYZ()", "#NAME?"),
            ("=SUM(", "#VALUE!"), ("=SQRT(-1)", "#NUM!"),
            ("=NA()", "#N/A"), ("=A1", "#CIRC!"),
            ("='SECRETXYZ'!A1", "#REF!"),
            ("=REPT(\"SECRETXYZ\",100000)", "#VALUE!"),
            ("=SEQUENCE(100000)", "#VALUE!")):
        values = evaluate_workbook(normalize_workbook(
            _wb({"A1": {"v": formula}})))[0]
        assert values["A1"] == code, (formula, values)
    # Wrong Python types plain, no echo, at every entry point.
    assert is_workbook_content(123) is False
    refused(lambda: parse_workbook(123))
    refused(lambda: parse_workbook(b"SECRETXYZ"))
    refused(lambda: parse_ref(123))
    refused(lambda: import_csv("SECRETXYZ"))
    refused(lambda: import_csv(None))
    refused(lambda: import_xlsx("SECRETXYZ"))
    refused(lambda: import_ods(None))
    refused(lambda: import_sheet_file(123, b"a,b"))
    refused(lambda: import_sheet_file("x.csv", "SECRETXYZ"))
    good = normalize_workbook(_wb({"A1": {"v": "2"}}))
    refused(lambda: insert_row(good, 0, "SECRETXYZ"))
    refused(lambda: insert_row(good, 0, True))
    refused(lambda: chart_data(good, 0, "SECRETXYZ"))
    # JS mirror wording: damaged/cell-shape refusals and the
    # plain formula-error words (code stays in the cell, a
    # typed "#hashtag" is not styled as an error).
    core = (_ROOT / "mainfiles/frontend/js/features/create"
            / "spreadsheet_core.js").read_text(encoding="utf-8")
    assert "This spreadsheet holds damaged" in core
    assert "A cell in this sheet could not be read." in core
    grid = (_ROOT / "mainfiles/frontend/js/features/create"
            / "spreadsheet.js").read_text(encoding="utf-8")
    for words in ("divides by zero", "could not use one of",
                  "a name Sangam does not", "points at a cell that no",
                  "reads itself, directly or"):
        assert words in grid, words
    assert "value.startsWith('#')" not in grid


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
                        f"sqlite+aiosqlite:///{tmp_path}/p51b122f.db")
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
        json={"username": "p51b122f_user",
              "password": "StrongPass123!"}).json()
    headers = {"Authorization": f"Bearer {data['access_token']}",
               "X-CSRF-Token": data["csrf_token"]}

    def refused(response, status=422):
        assert response.status_code == status, response.text
        _plain(response.json()["detail"])
        return response

    good = json.dumps(_wb({"A1": {"v": "2"},
                           "B1": {"v": "=A1*3"}}))
    made = client.post("/api/artifacts", headers=headers, json={
        "title": "Sheet", "type": "sheet", "content": good})
    assert made.status_code == 201, made.text
    aid = made.json()["id"]
    ok = client.post(f"/api/artifacts/{aid}/export",
                     headers=headers, json={"format": "csv"})
    assert ok.status_code == 200 and ok.content == b"2,6\r\n"
    # A damaged workbook cannot be saved (surrogate escaped
    # in the JSON, dict cell value), and inline damaged
    # content cannot be exported.
    sur = json.dumps(_wb({"A1": {"v": "a\ud800SECRETXYZ"}}))
    shape = json.dumps(_wb({"A1": {"v": {"x": "SECRETXYZ"}}}))
    for content in (sur, shape):
        refused(client.post("/api/artifacts", headers=headers,
                            json={"title": "Bad", "type": "sheet",
                                  "content": content}))
        refused(client.post(f"/api/artifacts/{aid}/export",
                            headers=headers,
                            json={"format": "xlsx",
                                  "content": content}))
    kept = client.post(f"/api/artifacts/{aid}/export",
                       headers=headers, json={"format": "csv"})
    assert kept.status_code == 200 and kept.content == b"2,6\r\n"


def test_docs_current_to_batch121():
    def read(rel):
        return (_ROOT / rel).read_text(encoding="utf-8")
    for rel in ("README.md", "docs/README.md",
                "docs/planning/HANDOVER.md", "ARCHITECTURE.md"):
        text = read(rel)
        assert "ea1e623db" in text, rel
        assert "4faeaf439" in text, rel  # batch-120 seam, history
        assert "d797f086e" in text, rel  # batch-119 seam, history
        assert "729" in text and "4 Partial" in text, rel
        assert "451,444" in text, rel
    assert "batches 1–121 merged" in read("README.md")
    assert "1,579" in read("README.md")
    assert "4,028 commits" in read("ARCHITECTURE.md")
    assert "3,556 B headroom" in read("ARCHITECTURE.md")
    index = read("docs/README.md")
    assert "1,102 tracked" in index and "1,094 tracked" in index
    assert "| `docs/planning/` | 1,016 |" in index
    assert "983 → 991" in index
    assert "972 → 983" in index
    links = read("docs/planning/ALL_GIVEN_LINKS.md")
    nums = [int(n) for n in re.findall(r"^\|\s*(\d+)\s*\|",
                                       links, re.M)]
    assert nums == list(range(1, 123))
    assert "count stays 122" in links
    assert "ea1e623db" in links
    assert "batches 19–126" in links
    rows = json.loads(read(
        "docs/planning/FEATURE_TRACEABILITY.json"))
    assert Counter(r["observed_status"] for r in rows) == {
        "Implemented": 729, "Partially implemented": 4}
