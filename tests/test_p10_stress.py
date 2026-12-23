"""P10-STRESS: stress/edge + everything-functional sweep.

Phase 10's new surfaces (poster/sheet/slides/automation depth/agent
tools) under malformed + huge content, formula abuse, import bombs,
two-account owner probes, corrupt stored JSON, and save concurrency.
Every abuse case must end in an honest error value/message — never a
hang, a 500, silent truncation, or a credential leak.
"""
from __future__ import annotations

import asyncio
import io
import json
import os
import sys
import zipfile
from pathlib import Path

import pytest

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _wb(cells, name="Sheet1"):
    return {"sangam_sheet": 1, "sheets": [
        {"name": name, "cells": {k: {"v": v} for k, v in cells.items()}}]}


def _ev(cells):
    from backend.spreadsheet import evaluate_workbook
    return evaluate_workbook(_wb(cells))[0]


# ------------------------------------------------------------- formula abuse
def test_power_tower_is_error_not_hang():
    assert _ev({"A1": "=9^(9^9)"})["A1"] == "#VALUE!"  # tower cap
    assert _ev({"A1": "=2^3^2"})["A1"] == 64  # ^ left-associative (Excel)
    assert _ev({"A1": "=2^100000"})["A1"] == "#VALUE!"
    assert _ev({"A1": "=2^10"})["A1"] == 1024


def test_deep_nesting_and_long_chains_are_error_values():
    assert str(_ev({"A1": "=" + "(" * 400 + "1" + ")" * 400})["A1"]).startswith("#")
    assert str(_ev({"A1": "=" + "-" * 900 + "1"})["A1"]).startswith("#")
    cells = {f"A{i}": f"=A{i + 1}" for i in range(1, 4000)}
    cells["A4000"] = "7"
    assert str(_ev(cells)["A1"]).startswith("#") or _ev(cells)["A1"] == 7


def test_concat_doubling_is_capped():
    cells = {"A1": "x" * 100}
    for i in range(2, 30):
        cells[f"A{i}"] = f"=A{i - 1}&A{i - 1}"
    assert _ev(cells)["A29"] == "#VALUE!"


def test_non_finite_and_huge_numbers_are_error_values():
    vals = _ev({"A1": "=1e308*1e308", "A2": "=1e308+1e308", "A3": "=1e999",
                "A4": "9" * 6000, "A5": "=DATE(2026,1,1)+1e18"})
    assert vals["A1"] == "#VALUE!" and vals["A2"] == "#VALUE!"
    assert vals["A3"] == "#VALUE!" or isinstance(vals["A3"], str)
    assert isinstance(vals["A4"], str)  # huge digit string stays text
    assert vals["A5"] == "#VALUE!"


def test_left_right_mid_negative_counts_are_errors():
    vals = _ev({"A1": '=LEFT("hello",-2)', "A2": '=RIGHT("hello",-1)',
                "A3": '=MID("hello",0,2)', "A4": '=LEFT("hello",2)'})
    assert vals["A1"] == vals["A2"] == vals["A3"] == "#VALUE!"
    assert vals["A4"] == "he"


# --------------------------------------------------------- workbook malformed
def test_normalize_rejects_malformed_shapes_honestly():
    from backend.spreadsheet import SpreadsheetError, normalize_workbook
    with pytest.raises(SpreadsheetError):
        normalize_workbook({"sangam_sheet": 1, "sheets": [
            {"name": "S", "cells": {}, "col_widths": [1, 2]}]})
    with pytest.raises(SpreadsheetError):
        normalize_workbook(_wb({"A1": "x" * 100_000}))


def test_duplicate_sheet_names_never_collide():
    from backend.spreadsheet import normalize_workbook
    wb = normalize_workbook({"sangam_sheet": 1, "sheets": [
        {"name": n, "cells": {}} for n in ("X", "X 3", "X", "x")]})
    names = [s["name"].lower() for s in wb["sheets"]]
    assert len(names) == len(set(names))


def test_corrupt_stored_json_degrades_honestly():
    from backend.poster_design import PosterDesignError, parse_poster_content
    from backend.slide_deck import SlideDeckError, parse_deck
    from backend.spreadsheet import SpreadsheetError, parse_workbook
    deep = "[" * 100_000 + "]" * 100_000
    with pytest.raises(SpreadsheetError):
        parse_workbook('{"sangam_sheet":1,"sheets":' + deep + "}")
    with pytest.raises(PosterDesignError):
        parse_poster_content(
            '{"version":1,"width":100,"height":100,"layers":' + deep + "}")
    with pytest.raises(SlideDeckError):
        parse_deck('{"sangam_slides":1,"slides":' + deep + "}")


def test_fill_and_structural_edits_are_bounded():
    from backend.spreadsheet import SpreadsheetError, fill_range, insert_row
    with pytest.raises(SpreadsheetError):
        fill_range(_wb({"A1": "1"}), 0, "A1", "A1:GR5000")
    with pytest.raises(SpreadsheetError):
        fill_range(_wb({"A1": "1"}), 9, "A1", "A1:B2")
    with pytest.raises(SpreadsheetError):
        insert_row(_wb({"A1": "1"}), 0, -5)


# ---------------------------------------------------------------- import bombs
def test_csv_import_errors_are_honest_not_crashes_or_truncation():
    from backend.spreadsheet import SpreadsheetError, import_csv
    with pytest.raises(SpreadsheetError):
        import_csv(b"a," + b"x" * 300_000 + b"\n")  # field over csv limit
    with pytest.raises(SpreadsheetError):
        import_csv(b"1\n" * 6000)  # over MAX_ROWS: no silent truncation
    with pytest.raises(SpreadsheetError):
        import_csv((",".join(["1"] * 300) + "\n").encode())  # over MAX_COLS


def test_xlsx_zip_bomb_rejected_before_expansion():
    from backend.spreadsheet import SpreadsheetError, import_xlsx
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("xl/sharedStrings.xml", "<sst><si><t>" + "x" * 80_000_000
                   + "</t></si></sst>")
        z.writestr("xl/workbook.xml", "<workbook/>")
    assert len(buf.getvalue()) < 1_000_000
    with pytest.raises(SpreadsheetError):
        import_xlsx(buf.getvalue())


# ------------------------------------------------------------------- poster
def test_poster_png_huge_layers_bounded():
    from backend.poster_design import PosterDesignError, render_poster_png, validate_poster_design
    design = validate_poster_design({
        "version": 1, "width": 4000, "height": 4000,
        "layers": [{"id": f"l{i}", "type": "shape", "shape": "rect",
                    "x": 0, "y": 0, "w": 8000, "h": 8000, "fill": "#FF0000"}
                   for i in range(3)]})
    with pytest.raises(PosterDesignError):
        render_poster_png(design, 1)


def test_poster_inline_image_total_capped():
    from backend.poster_design import PosterDesignError, validate_poster_design
    layer = {"type": "image", "x": 0, "y": 0, "w": 10, "h": 10,
             "source": {"kind": "data",
                        "data_url": "data:image/png;base64," + "QUJD" * 80_000}}
    with pytest.raises(PosterDesignError):
        validate_poster_design({"version": 1, "width": 100, "height": 100,
                                "layers": [{**layer, "id": f"l{i}"}
                                           for i in range(100)]})


# ------------------------------------------------------------------- slides
def test_slide_numbers_bool_and_non_finite_default():
    from backend.slide_deck import parse_deck
    deck = parse_deck(json.dumps({"sangam_slides": 1, "slides": [
        {"blocks": [{"kind": "text", "text": "hi", "x": True,
                     "y": float("nan"), "size": float("inf")}]}]}))
    block = deck["slides"][0]["blocks"][0]
    assert block["x"] == 6 and block["y"] == 6 and block["size"] == 20
    json.dumps(deck, allow_nan=False)  # stored form is strict JSON


def test_markdown_deck_over_caps_is_honest_error():
    from backend.slide_deck import SlideDeckError, markdown_to_deck
    with pytest.raises(SlideDeckError):
        markdown_to_deck("\n---\n".join(f"# T{i}" for i in range(500)))
    with pytest.raises(SlideDeckError):
        markdown_to_deck("# T\n- " + "x" * 100_000)


def test_deck_total_image_chars_capped():
    from backend.slide_deck import SlideDeckError, parse_deck
    block = {"kind": "image", "src": "data:image/png;base64," + "QUJD" * 600_000}
    deck = {"sangam_slides": 1, "slides": [
        {"blocks": [{**block, "id": f"b{j}"} for j in range(10)]}]}
    with pytest.raises(SlideDeckError):
        parse_deck(json.dumps(deck))


def test_pptx_export_of_huge_markdown_deck_refused_fast():
    from backend.document_export import DocumentExportError, export_document
    with pytest.raises(DocumentExportError):
        export_document("t", "\n---\n".join(f"# T{i}\n- x"
                                            for i in range(5000)),
                        "slides", "pptx")


def test_pdf_image_zlib_bomb_skipped():
    import base64
    import struct
    import zlib

    from backend.document_export import _pdf_image
    def chunk(kind, data):
        body = struct.pack(">I", len(data)) + kind + data
        return body + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    ihdr = struct.pack(">IIBBBBB", 100, 100, 8, 2, 0, 0, 0)
    idat = zlib.compress(b"\x00" * 50_000_000)  # expands far past 100x100
    png = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
           + chunk(b"IDAT", idat) + chunk(b"IEND", b""))
    src = "data:image/png;base64," + base64.b64encode(png).decode()
    assert _pdf_image(src) is None


# ----------------------------------------------------------------- workflows
def test_bundle_scrub_covers_url_headers_and_bare_keys():
    from backend.workflows import workflow_bundle
    definition = {"nodes": [{"id": "a", "type": "http_request", "config": {
        "url": "https://api.example.com/v1?api_key=SECRET123&x=1",
        "headers": ["Authorization: Bearer SECRET456"],
        "auth": "SECRET789",
        "nested": {"token": "SECRET000",
                   "note": "Bearer SECRET111 via {{input.key}}"},
        "body": '{"password": "SECRET222"}',
    }}], "edges": []}
    out = json.dumps(workflow_bundle("t", definition))
    for secret in ("SECRET123", "SECRET456", "SECRET789", "SECRET000",
                   "SECRET111", "SECRET222"):
        assert secret not in out
    assert "{{input.key}}" in out  # template refs are not secrets


def test_workflow_validation_and_rerun_corrupt_inputs():
    from backend.workflows import WorkflowError, plan_rerun_from_step, validate_definition
    node = {"id": "a", "type": "text", "config": {"text": "hi"}}
    with pytest.raises(WorkflowError):
        validate_definition({"nodes": [node], "edges": [
            {"from": "a", "to": "a"}] * 5000})
    with pytest.raises(WorkflowError):
        validate_definition({"nodes": [{**node, "timeout_seconds": True}],
                             "edges": []})
    plan = plan_rerun_from_step({"nodes": [node], "edges": []},
                                {"a": "succeeded"}, "a")
    assert plan["rerun"] == ["a"]
    plan = plan_rerun_from_step({"nodes": [node], "edges": []},
                                ["corrupt"], "a")
    assert plan["rerun"] == ["a"]


def test_data_transform_huge_items_refused():
    from backend.workflows import execute_definition
    definition = {"nodes": [{"id": "a", "type": "data_transform",
                             "config": {"op": "reverse",
                                        "items": list(range(200_000))}}],
                  "edges": []}
    _outputs, results, error = asyncio.run(
        execute_definition(definition, {}))
    assert results["a"]["status"] == "failed" and error


# ---------------------------------------------------------------- agent tools
def test_tool_schema_enforces_bounds_and_types():
    from backend.tools.schemas import ToolDefinition, validate_tool_arguments
    tool = ToolDefinition(name="t", description="t", parameters={
        "type": "object", "additionalProperties": False,
        "properties": {"limit": {"type": "integer", "minimum": 1,
                                 "maximum": 50},
                       "name": {"type": "string", "maxLength": 5},
                       "ratio": {"type": "number"}},
        "required": []})
    assert not validate_tool_arguments(tool, {"limit": 10 ** 9})[0]
    assert not validate_tool_arguments(tool, {"limit": True})[0]
    assert not validate_tool_arguments(tool, {"name": "x" * 100})[0]
    assert not validate_tool_arguments(tool, {"ratio": float("nan")})[0]
    assert validate_tool_arguments(tool, {"limit": 5, "name": "ok"})[0]


def test_structured_fallback_deep_json_and_directive_flood():
    from backend.tools.structured_fallback import parse_arguments_json, parse_tool_directives
    assert parse_arguments_json("[" * 100_000 + "]" * 100_000) == {}
    flood = '```sangam-tool\n{"tool":"x","arguments":{}}\n```\n' * 5000
    calls, _cleaned = parse_tool_directives(flood, {"x"})
    assert 0 < len(calls) <= 16


# ------------------------------------------------- API: owner + concurrency
def _api_client(tmp_path, monkeypatch):
    import backend.calendar_events  # noqa: F401
    import backend.distribution  # noqa: F401
    import backend.goal_models  # noqa: F401
    import backend.life_data  # noqa: F401
    import backend.models  # noqa: F401
    import backend.quick_notes  # noqa: F401
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient
    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/p10stress.db")
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth(client, username):
    creds = {"username": username, "password": "StrongPass123!"}
    resp = client.post("/api/auth/register", json=creds)
    if resp.status_code != 201:
        async def _seed():
            from backend.auth import _hash_password
            from backend.database import AsyncSessionLocal
            from backend.models import User
            async with AsyncSessionLocal() as db:
                db.add(User(username=username, password_salt="00",
                            password_hash=_hash_password(
                                "StrongPass123!", "00")))
                await db.commit()
        asyncio.run(_seed())
        resp = client.post("/api/auth/login", json=creds)
    assert resp.status_code in (200, 201), resp.text
    data = resp.json()
    client.cookies.clear()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _second(client, username):
    from fastapi.testclient import TestClient
    other = TestClient(client.app)
    return other, _auth(other, username)


def test_new_surfaces_owner_scoped_two_accounts(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client, "stress_owner")
    sheet = client.post("/api/artifacts", headers=headers, json={
        "title": "S", "type": "sheet",
        "content": json.dumps(_wb({"A1": "1"}))})
    assert sheet.status_code == 201, sheet.text
    artifact_id = sheet.json()["id"]
    other, other_headers = _second(client, "stress_snoop")
    assert other.get(f"/api/artifacts/{artifact_id}",
                     headers=other_headers).status_code == 404
    assert other.put(f"/api/artifacts/{artifact_id}", headers=other_headers,
                     json={"content": "x"}).status_code == 404
    assert other.post(f"/api/artifacts/{artifact_id}/export",
                      headers=other_headers,
                      json={"format": "csv"}).status_code == 404
    assert other.delete(f"/api/artifacts/{artifact_id}",
                        headers=other_headers).status_code == 404
    # Malformed new-surface content is 422 for the owner, never 500.
    for payload in (
            {"title": "P", "type": "poster", "content": "{broken"},
            {"title": "D", "type": "slides",
             "content": '{"sangam_slides":1,"slides":[]}'},
            {"title": "S2", "type": "sheet",
             "content": '{"sangam_sheet":1,"sheets":[{"name":"S",'
                        '"cells":{},"col_widths":[1]}]}'}):
        resp = client.post("/api/artifacts", headers=headers, json=payload)
        assert resp.status_code == 422, (payload, resp.text)
    # A doc whose text merely looks like deck JSON still saves.
    doc = client.post("/api/artifacts", headers=headers, json={
        "title": "Notes", "type": "doc",
        "content": '{"sangam_slides":1,"slides":[]}'})
    assert doc.status_code == 201, doc.text


def test_artifact_save_concurrency_expected_version(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client, "stress_concurrent")
    created = client.post("/api/artifacts", headers=headers, json={
        "title": "Doc", "type": "doc", "content": "v1"})
    artifact_id = created.json()["id"]
    ok = client.put(f"/api/artifacts/{artifact_id}", headers=headers,
                    json={"content": "v2", "expected_version": 1})
    assert ok.status_code == 200 and ok.json()["version"] == 2
    stale = client.put(f"/api/artifacts/{artifact_id}", headers=headers,
                       json={"content": "v3-stale", "expected_version": 1})
    assert stale.status_code == 409
    got = client.get(f"/api/artifacts/{artifact_id}", headers=headers).json()
    assert got["content"] == "v2"  # stale write never landed


def test_agent_artifact_tools_validate_new_types(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client, "stress_agent")
    me = client.get("/api/auth/me", headers=headers)
    assert me.status_code == 200, me.text
    username = me.json()["username"]

    async def _lookup():
        from backend.database import AsyncSessionLocal
        from backend.models import User
        from sqlalchemy import select
        async with AsyncSessionLocal() as db:
            user = await db.scalar(
                select(User).where(User.username == username))
            return user.id
    owner_id = asyncio.run(_lookup())
    from backend.auth import tool_owner_id
    from backend.tools import feature_tools
    token = tool_owner_id.set(owner_id)
    try:
        bad_deck = asyncio.run(feature_tools.create_artifact_handler(
            "Deck", '{"sangam_slides":1,"slides":[]}', type="slides"))
        assert "error" in bad_deck
        bad_sheet = asyncio.run(feature_tools.create_artifact_handler(
            "Sheet", '{"sangam_sheet":1,"sheets":[]}', type="sheet"))
        assert "error" in bad_sheet
        good = asyncio.run(feature_tools.create_artifact_handler(
            "Poster", json.dumps({"version": 1, "width": 200, "height": 200,
                                  "layers": []}), type="poster"))
        assert good.get("ok"), good
        poster_id = good["artifact"]["id"]
        corrupt = asyncio.run(feature_tools.update_artifact_handler(
            poster_id, content="{not a poster"))
        assert "error" in corrupt
        got = asyncio.run(feature_tools.get_artifact_handler(poster_id))
        assert json.loads(got["content"])["version"] == 1  # unchanged
    finally:
        tool_owner_id.reset(token)
