"""P12-STRESS: stress/edge + everything-functional hunt.

Areas previous passes could not see: diagram import at scale (layout /
verification are quadratic and uncapped), document extraction of
zip-bomb Office files and huge plain text, deep-nesting corrupt JSON
in the shared guards, import bundles with inf/NaN/huge fields,
calendar import body/event bounds, settings data-import value sizes,
backup verify/prune on corrupt manifests, long-history data export,
and the calendar import/export controls' error feedback.

Every abuse case must end in an honest error value/message — never a
hang, a 500, silent truncation, or a fake success.
"""
from __future__ import annotations

import asyncio
import io
import json
import os
import struct
import sys
import zipfile
import zlib
from pathlib import Path

import pytest

os.environ["TEST_MODE"] = "1"
os.environ.setdefault("SANGAM_MOCK_PROVIDER", "1")
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

DEEP = "[" * 100_000 + "]" * 100_000


def _client(tmp_path, monkeypatch):
    import backend.models  # noqa: F401
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/p12.db")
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
    data = resp.json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}, data


# ---------------------------------------------------------- diagram import
def test_diagram_import_node_cap_is_honest_error_not_hang():
    from backend.diagram_import import import_diagram_ir

    content = "flowchart LR\n" + "\n".join(
        f"A{i}-->A{i + 1}" for i in range(1500))
    result = import_diagram_ir("mermaid", content)
    assert result["diagram"] is None
    assert result["errors"]
    assert "1,000" in result["errors"][0]["message"]


def test_diagram_import_content_cap_and_error_list_cap():
    from backend.diagram_import import import_diagram_ir

    big = import_diagram_ir("mermaid", "flowchart LR\n" + "x" * 2_100_000)
    assert big["diagram"] is None and big["errors"]
    junk = import_diagram_ir(
        "mermaid", "flowchart LR\n" + "junk line here\n" * 5000)
    assert junk["diagram"] is None
    assert len(junk["errors"]) <= 101
    assert "more" in junk["errors"][-1]["message"]


def test_diagram_import_excalidraw_deep_json_and_extreme_geometry():
    from backend.diagram_import import import_diagram_ir

    deep = import_diagram_ir("excalidraw", DEEP)
    assert deep["diagram"] is None and deep["errors"]

    payload = json.dumps({"elements": [
        {"id": "a", "type": "rectangle", "x": 1e999, "y": 0,
         "width": 10, "height": 10},
        {"id": "b", "type": "rectangle", "x": 10 ** 400, "y": 0,
         "width": 10, "height": 10},
    ]})
    result = import_diagram_ir("excalidraw", payload)
    assert result["diagram"] is not None
    for node in result["nodes"]:
        assert abs(node["x"]) < 10_000_000


def test_diagram_import_drawio_entity_bomb_and_extreme_geometry():
    from backend.diagram_import import import_diagram_ir

    bomb = (
        '<?xml version="1.0"?><!DOCTYPE mxfile [<!ENTITY a "xxxxxxxxxx">'
        '<!ENTITY b "&a;&a;&a;&a;&a;&a;&a;&a;&a;&a;">'
        '<!ENTITY c "&b;&b;&b;&b;&b;&b;&b;&b;&b;&b;">]>'
        '<mxfile><diagram><mxGraphModel><root><mxCell id="0"/>'
        '<mxCell id="1" parent="0"/>'
        '<mxCell id="2" value="&c;" vertex="1" parent="1"/>'
        "</root></mxGraphModel></diagram></mxfile>")
    result = import_diagram_ir("drawio", bomb)
    assert result["diagram"] is None and result["errors"]

    extreme = (
        '<mxfile><diagram><mxGraphModel><root><mxCell id="0"/>'
        '<mxCell id="1" parent="0"/>'
        '<mxCell id="2" value="Box" vertex="1" parent="1">'
        '<mxGeometry x="1e999" y="0" width="120" height="48"/>'
        "</mxCell></root></mxGraphModel></diagram></mxfile>")
    result = import_diagram_ir("drawio", extreme)
    assert result["diagram"] is not None
    assert abs(result["nodes"][0]["x"]) < 10_000_000


def test_diagram_import_long_label_is_bounded():
    from backend.diagram_import import import_diagram_ir

    content = 'flowchart LR\nA["' + "x" * 100_000 + '"] --> B'
    result = import_diagram_ir("mermaid", content)
    assert result["diagram"] is not None
    labels = [c["label"] for c in result["diagram"]["components"]]
    assert max(len(label) for label in labels) <= 1000


# ------------------------------------------------------- document extraction
def test_extract_plain_text_is_capped_with_honest_note(tmp_path):
    from backend.document import MAX_EXTRACTED_CHARS, extract_text

    path = tmp_path / "big.txt"
    path.write_text("a" * (MAX_EXTRACTED_CHARS + 500_000), encoding="utf-8")
    out = extract_text(path, "txt")
    assert len(out) <= MAX_EXTRACTED_CHARS + 200
    assert "truncat" in out.lower()


def _docx_bytes(document_xml: str) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", "<Types/>")
        zf.writestr("word/document.xml", document_xml)
    return buf.getvalue()


def test_extract_docx_zip_bomb_refused_before_decode(tmp_path):
    from backend.document import extract_text

    # ~70 MB of XML comments compresses to almost nothing; the declared
    # uncompressed size must refuse it before python-docx inflates it.
    xml = ("<?xml version='1.0'?><w:document "
           "xmlns:w='http://schemas.openxmlformats.org/wordprocessingml/2006/main'>"
           "<!--" + "a" * 70_000_000 + "--><w:body/></w:document>")
    path = tmp_path / "bomb.docx"
    path.write_bytes(_docx_bytes(xml))
    assert path.stat().st_size < 1_000_000
    out = extract_text(path, "docx")
    assert "too large" in out.lower()


def test_extract_docx_huge_text_is_capped_with_note(tmp_path):
    import docx
    from backend.document import MAX_EXTRACTED_CHARS, extract_text

    doc = docx.Document()
    for _ in range(3000):
        doc.add_paragraph("b" * 1000)
    path = tmp_path / "huge.docx"
    doc.save(path)
    out = extract_text(path, "docx")
    assert len(out) <= MAX_EXTRACTED_CHARS + 200
    assert "truncat" in out.lower()


def test_extract_xlsx_wide_sheet_is_bounded(tmp_path):
    import openpyxl
    from backend.document import extract_text

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.cell(row=1, column=1, value="head")
    ws.cell(row=1, column=5000, value="far")
    path = tmp_path / "wide.xlsx"
    wb.save(path)
    out = extract_text(path, "xlsx")
    assert max(len(line) for line in out.splitlines()) < 5000


def test_extract_image_ocr_pixel_bomb_refused(tmp_path, monkeypatch, real_pil):
    from backend import document

    # Minimal PNG whose IHDR declares 20000x20000 (400 MP) with no image
    # data behind it: the pixel budget must refuse before any decode.
    def chunk(tag: bytes, data: bytes) -> bytes:
        return (struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    ihdr = struct.pack(">IIBBBBB", 20000, 20000, 8, 2, 0, 0, 0)
    png = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
           + chunk(b"IEND", b""))
    path = tmp_path / "bomb.png"
    path.write_bytes(png)
    monkeypatch.setattr(document, "OCR_AVAILABLE", True, raising=False)
    monkeypatch.setattr(document, "Image", real_pil, raising=False)
    out = document.extract_text(path, "png")
    assert "too large" in out.lower()


# ------------------------------------------------- deep-nesting corrupt JSON
def test_deep_nesting_corrupt_json_guards_degrade(tmp_path):
    from backend.json_store import read_json
    from backend.jsonutil import loads_or
    from backend.settings_blob import SettingsBlobCorrupt, parse_settings_blob

    assert loads_or(DEEP, {"fallback": 1}) == {"fallback": 1}
    assert parse_settings_blob(DEEP) == {}
    with pytest.raises(SettingsBlobCorrupt):
        parse_settings_blob(DEEP, for_write=True)
    store = tmp_path / "store.json"
    store.write_text(DEEP, encoding="utf-8")
    assert read_json(store, {"empty": True}) == {"empty": True}


def test_eval_corpus_deep_nesting_is_honest_error():
    from backend.eval_depth import parse_external_corpus

    with pytest.raises(ValueError):
        parse_external_corpus("generic", DEEP)
    deep_list: list = []
    cursor = deep_list
    for _ in range(5000):
        nxt: list = []
        cursor.append(nxt)
        cursor = nxt
    nested = json.dumps([{"prompt": "q", "expected": "a",
                          "history": deep_list}])
    with pytest.raises(ValueError):
        parse_external_corpus("longmemeval", nested)


def test_package_and_workflow_bundle_deep_nesting_honest():
    from backend.distribution import PACKAGE_FORMAT, PACKAGE_VERSION, validate_package
    from backend.workflows import WorkflowError, parse_workflow_bundle

    deep_items: list = []
    cursor = deep_items
    for _ in range(5000):
        nxt = []
        cursor.append(nxt)
        cursor = nxt
    with pytest.raises(ValueError):
        validate_package({"format": PACKAGE_FORMAT,
                          "version": PACKAGE_VERSION,
                          "items": [{"kind": "note", "x": deep_items}],
                          "checksum": "0" * 64})
    with pytest.raises(WorkflowError):
        parse_workflow_bundle({
            "format": "sangam-workflow-bundle", "name": "x",
            "definition": {"nodes": [{"id": "a", "type": "transform",
                                      "config": {"op": "upper",
                                                 "deep": deep_items}}],
                           "edges": []},
            "checksum": "0" * 64})


def test_workflow_bundle_huge_config_refused():
    from backend.workflows import WorkflowError, parse_workflow_bundle

    with pytest.raises(WorkflowError):
        parse_workflow_bundle({"nodes": [
            {"id": "a", "type": "transform",
             "config": {"op": "upper", "blob": "x" * 3_000_000}}],
            "edges": []})


def test_agent_bundle_inf_nan_and_huge_prompt():
    from backend.agent_depth import validate_bundle

    clean, _report = validate_bundle(
        {"name": "A", "max_steps": float("inf"),
         "cost_budget": float("nan"),
         "system_prompt": "x" * 500_000}, set())
    assert clean is not None
    assert 1 <= clean["max_steps"] <= 25
    assert clean["cost_budget"] == clean["cost_budget"]  # not NaN
    assert len(clean["system_prompt"]) <= 100_000


# ------------------------------------------------------------------ calendar
def test_parse_ics_event_count_cap():
    from backend.calendar_events import CalendarError, parse_ics

    event = ("BEGIN:VEVENT\r\nUID:{i}\r\nDTSTART:20260101T100000Z\r\n"
             "SUMMARY:e{i}\r\nEND:VEVENT\r\n")
    text = ("BEGIN:VCALENDAR\r\n"
            + "".join(event.format(i=i) for i in range(2001))
            + "END:VCALENDAR")
    with pytest.raises(CalendarError):
        parse_ics(text)


def test_parse_ics_rejects_non_calendar_text():
    # P12 milestone sweep: picking a wrong/malformed file reported
    # "Import complete: 0 new" — a success toast for a file that is
    # not a calendar at all. Refuse honestly; an empty but real
    # calendar (BEGIN:VCALENDAR, no events) still imports as zero.
    from backend.calendar_events import CalendarError, parse_ics

    with pytest.raises(CalendarError):
        parse_ics("this is not a calendar at all {{{")
    with pytest.raises(CalendarError):
        parse_ics("")
    empty = parse_ics("BEGIN:VCALENDAR\r\nVERSION:2.0\r\nEND:VCALENDAR")
    assert empty["events"] == [] and empty["skipped"] == 0


def test_calendar_import_oversized_body_is_413(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    headers, _ = _auth(client, "p12_cal")
    resp = client.post(
        "/api/calendar/import", headers={**headers,
                                        "Content-Type": "text/calendar"},
        content=b"x" * 6_100_000)
    assert resp.status_code == 413, resp.text[:200]


# ------------------------------------------------------------- data import
def test_data_import_huge_values_and_key_flood_refused(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    headers, _ = _auth(client, "p12_data")
    resp = client.post("/api/user/data-import", headers=headers, json={
        "settings": {"accountSystemPrompt": "x" * 500_000}})
    assert resp.status_code == 422, resp.text[:200]
    resp = client.post("/api/user/data-import", headers=headers, json={
        "settings": {f"junk{i}": i for i in range(5000)}})
    assert resp.status_code == 422, resp.text[:200]
    # A normal import still applies.
    resp = client.post("/api/user/data-import", headers=headers, json={
        "settings": {"displayName": "Asha"}})
    assert resp.status_code == 200, resp.text[:200]
    assert resp.json()["applied"] == ["displayName"]


def test_data_export_long_history_shape_and_owner_scope(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    headers, _me = _auth(client, "p12_export")

    import secrets as _secrets

    from backend.auth import _hash_password
    from backend.database import get_engine
    from backend.models import Chat, Message, User
    from sqlalchemy import select
    from sqlalchemy.ext.asyncio import AsyncSession

    async def seed():
        async with AsyncSession(get_engine()) as db:
            owner_id = await db.scalar(
                select(User.id).where(User.username == "p12_export"))
            salt = _secrets.token_hex(16)
            db.add(User(username="p12_other", password_salt=salt,
                        password_hash=_hash_password("StrongPass123!", salt)))
            for c in range(31):  # chat 30 stays empty on purpose
                chat = Chat(id=f"{c:012x}", title=f"chat {c}",
                            owner_id=owner_id, model="m")
                db.add(chat)
                for m in range(20 if c < 30 else 0):
                    db.add(Message(id=f"{c:04x}{m:08x}", chat_id=chat.id,
                                   role="user", content=f"msg {c}-{m}"))
            await db.commit()

    asyncio.run(seed())
    resp = client.get("/api/user/data-export", headers=headers)
    assert resp.status_code == 200, resp.text[:200]
    payload = resp.json()
    assert payload["format"] == "sangam-my-data"
    assert len(payload["chats"]) == 31
    assert sum(len(c["messages"]) for c in payload["chats"]) == 600
    assert payload["chats"][0]["messages"][0]["content"].startswith("msg ")
    assert payload["chats"][-1]["messages"] == []
    login = client.post("/api/auth/login", json={
        "username": "p12_other", "password": "StrongPass123!"})
    assert login.status_code == 200, login.text
    other = {"Authorization": f"Bearer {login.json()['access_token']}"}
    resp = client.get("/api/user/data-export", headers=other)
    assert resp.json()["chats"] == []


# -------------------------------------------------------------------- backup
def test_backup_verify_corrupt_manifest_shapes(tmp_path):
    from backend.backup_jobs import verify_backup_folder

    folder = tmp_path / "sangam-backup-x"
    folder.mkdir()
    for manifest in ("[1,2,3]", DEEP,
                     json.dumps({"sangam_backup": 1, "files": ["junk"],
                                 "database": {"path": "../../etc/passwd"}}),
                     json.dumps({"sangam_backup": 1,
                                 "files": [{"path": "../outside.txt",
                                            "sha256": "0" * 64}],
                                 "database": "junk"})):
        (folder / "manifest.json").write_text(manifest, encoding="utf-8")
        ok, detail = verify_backup_folder(folder)
        assert ok is False and detail


def test_backup_prune_corrupt_manifest_does_not_sink_backup(tmp_path):
    import sqlite3

    from backend.backup_jobs import create_backup

    source = tmp_path / "live.db"
    conn = sqlite3.connect(source)
    conn.execute("CREATE TABLE t (id INTEGER)")
    conn.execute("INSERT INTO t VALUES (1)")
    conn.commit()
    conn.close()
    dest = tmp_path / "backups"
    stale = dest / "sangam-backup-20200101-000000-deadbeef"
    stale.mkdir(parents=True)
    (stale / "manifest.json").write_text(DEEP, encoding="utf-8")
    result = create_backup(destination=dest, retention=1,
                           db_path=source, chroma_dir=tmp_path / "no-chroma")
    assert result["ok"] is True, result
    assert Path(result["path"]).is_dir()


def test_json_store_disk_full_preserves_original(tmp_path, monkeypatch):
    from backend import json_store

    store = tmp_path / "store.json"
    store.write_text(json.dumps({"keep": 1}), encoding="utf-8")

    def boom(*_args, **_kwargs):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(json_store.os, "fsync", boom)
    with pytest.raises(OSError):
        json_store.atomic_update(store, lambda _cur: ({"keep": 2}, None),
                                 default={})
    assert json.loads(store.read_text(encoding="utf-8")) == {"keep": 1}
    assert not list(tmp_path.glob("*.tmp"))


# ------------------------------------------------- calendar controls (static)
def test_calendar_import_export_controls_report_errors():
    js = (_ROOT / "mainfiles/frontend/js/features/calendar/calendar.js"
          ).read_text(encoding="utf-8")
    import_block = js.split("querySelector('[data-cal-import]')", 1)[1][:1400]
    assert "catch" in import_block
    assert "Import failed" in import_block
    export_block = js.split("action === 'export'", 1)[1].split("action ===", 1)[0]
    assert "catch" in export_block


def test_diagram_export_huge_canvas_refused():
    from backend.diagram_import import export_standalone_svg, render_png_2x

    diagram = {"schema_version": 1, "diagram_type": "architecture",
               "meta": {"title": "x", "evidence": "illustrative"},
               "components": [{"id": "A", "type": "module", "label": "A"}],
               "connections": []}
    nodes = [{"id": "A", "label": "A", "shape": "box",
              "x": 900_000, "y": 900_000, "w": 120, "h": 48}]
    with pytest.raises(ValueError):
        export_standalone_svg(diagram, nodes)
    with pytest.raises(ValueError):
        render_png_2x(diagram, nodes)


def test_package_import_notebook_drops_are_reported(tmp_path, monkeypatch):
    from backend.distribution import PACKAGE_FORMAT, PACKAGE_VERSION

    client = _client(tmp_path, monkeypatch)
    headers, _ = _auth(client, "p12_pkg")
    notes = [{"title": f"n{i}", "content": "x"} for i in range(205)]
    notes.append({"title": "", "content": "untitled"})
    package = {"format": PACKAGE_FORMAT, "version": PACKAGE_VERSION,
               "items": [{"kind": "notebook", "name": "Imported",
                          "notes": notes,
                          "sources": [{"kind": "url",
                                       "ref": "ftp://example.invalid/x"}]}]}
    resp = client.post("/api/distribution/packages/import",
                       headers=headers, json={"package": package})
    assert resp.status_code == 201, resp.text[:300]
    payload = resp.json()
    assert payload["created"][0]["notes"] == 200
    reasons = " ".join(s["reason"] for s in payload["skipped"])
    assert "6 notes could not be imported" in reasons
    assert "1 source could not be imported" in reasons
