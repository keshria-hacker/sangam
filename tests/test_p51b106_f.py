"""P51B106-F features/documents + docs/structure + tabs/journeys.

Document export plain states, probed first at base f4a91e535:
an export whose plain note carries an em dash (multi-sheet CSV/
HTML/text/Markdown, sheet PDF filter/hidden notes, ODS/XLSX
leftover notes) crashed the route building the
X-Sangam-Export-Note header (latin-1 encode) — a 500 and no
download instead of the file with its note. A blank sheet/deck
(structured JSON, so non-empty text) exported a blank file with
a success message — a 0-byte CSV. An unreadable sheet raised
SpreadsheetError past the route's DocumentExportError catch
(raw 500). The unsupported-format message echoed the asked-for
format unbounded. Tracked Word export of identical versions
claimed changes were marked, and of two blank versions
succeeded blank. The frontend said nothing while exporting,
never showed the tracked-export note, and failure did not say
nothing was downloaded. Docs re-based to batches 1-105 /
f4a91e535 / 1,014 MD. Tabs/journeys live results are in
P51B106-F.md.
"""
import json
import os
import re
import sys
from pathlib import Path
from urllib.parse import unquote

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _sheet(cells, **sheet_kw):
    return json.dumps({"sangam_sheet": 1, "active": 0, "sheets": [
        {"name": "Sheet1", "cells": cells, **sheet_kw}]})


def _deck(slides):
    return json.dumps({"sangam_slides": 1, "slides": slides})


_TWO_SHEETS = json.dumps({"sangam_sheet": 1, "active": 0, "sheets": [
    {"name": "A", "cells": {"A1": {"v": "x"}}},
    {"name": "B", "cells": {"A1": {"v": "y"}}}]})


def test_export_note_header_carries_plain_words():
    from backend.api_routes.artifacts_routes import _export_response

    for fmt in ("csv", "html", "txt", "md"):
        resp = _export_response("T", _TWO_SHEETS, "sheet", fmt)
        assert resp.status_code == 200
        note = unquote(resp.headers["x-sangam-export-note"])
        assert "only the first sheet" in note
        assert "— export as Excel or ODS" in note
    hidden = _sheet({"A1": {"v": "x"}, "A2": {"v": "y"}},
                    hidden_rows=[2])
    resp = _export_response("T", hidden, "sheet", "pdf")
    assert "hidden row" in unquote(
        resp.headers["x-sangam-export-note"])


def test_empty_sheet_and_deck_refused_plainly():
    import pytest
    from backend.document_export import DocumentExportError, export_document

    for content, typ, fmt, words in [
            (_sheet({}), "sheet", "csv", "type something in a cell"),
            (_sheet({"A1": {"v": "  "}}), "sheet", "xlsx",
             "type something in a cell"),
            (",,,\n,,", "sheet", "csv", "type something in a cell"),
            (_deck([{"id": "s1", "blocks": []}]), "slides", "pptx",
             "add words or a picture"),
            (_deck([{"id": "s1", "blocks": [
                {"kind": "text", "text": "  "}]}]), "slides", "pdf",
             "add words or a picture"),
            ("# \n\n## ", "slides", "handout",
             "add words or a picture"),
            ("---\n\n---", "doc", "pdf", "write something first")]:
        with pytest.raises(DocumentExportError) as exc:
            export_document("T", content, typ, fmt)
        assert words in str(exc.value)
    # Real content in any of its forms still exports.
    assert export_document(
        "T", _sheet({"A1": {"v": "", "note": "hi"}}),
        "sheet", "xlsx").data[:2] == b"PK"
    assert export_document(
        "T", _deck([{"id": "s1", "blocks": [
            {"kind": "shape", "shape": "rect"}]}]),
        "slides", "pptx").data[:2] == b"PK"
    assert export_document(
        "T", _deck([{"id": "s1", "blocks": [],
                     "notes": "say this"}]),
        "slides", "pptx").data[:2] == b"PK"


def test_unreadable_sheet_and_bad_format_plain():
    import pytest
    from backend.document_export import DocumentExportError, export_document

    with pytest.raises(DocumentExportError) as exc:
        export_document(
            "T", _sheet({"A1": {"v": "x"}}, charts=[{"kind": "bar"}]),
            "sheet", "xlsx")
    assert "could not be read for export" in str(exc.value)
    with pytest.raises(DocumentExportError) as exc:
        export_document("T", "hello", "doc", "x" * 5000)
    message = str(exc.value)
    assert "not available" in message and len(message) < 200
    assert "xxxx" not in message


def test_tracked_export_blank_and_no_changes_plain():
    import pytest
    from backend.document_export import (
        DocumentExportError,
        export_tracked_docx,
    )

    with pytest.raises(DocumentExportError):
        export_tracked_docx("T", "", "  ")
    same = export_tracked_docx("T", "hello", "hello")
    assert same.note.startswith("No changes between these versions")
    changed = export_tracked_docx("T", "hello", "hello world")
    assert "tracked changes marked" in changed.note


def test_export_api_plain_states(tmp_path, monkeypatch):
    import asyncio

    import backend.models  # noqa: F401
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/p51b106f.db")
    reset_engine_for_testing()

    async def _create():
        async with get_engine().begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create())
    client = TestClient(create_app())
    creds = {"username": "p51b106f_user", "password": "StrongPass123!"}
    data = client.post("/api/auth/register", json=creds).json()
    headers = {"Authorization": f"Bearer {data['access_token']}",
               "X-CSRF-Token": data["csrf_token"]}

    created = client.post("/api/artifacts", headers=headers, json={
        "title": "Costs", "type": "sheet", "content": _TWO_SHEETS})
    assert created.status_code == 201, created.text
    art_id = created.json()["id"]
    resp = client.post(f"/api/artifacts/{art_id}/export",
                       headers=headers, json={"format": "csv"})
    assert resp.status_code == 200, resp.text
    assert resp.content in {b"x\r\n", b"x\n"}
    assert "only the first sheet" in unquote(
        resp.headers["x-sangam-export-note"])

    empty = client.post(f"/api/artifacts/{art_id}/export",
                        headers=headers,
                        json={"format": "csv", "content": _sheet({})})
    assert empty.status_code == 422
    assert "type something in a cell" in empty.json()["detail"]

    missing = client.post("/api/artifacts/nope/export",
                          headers=headers, json={"format": "pdf"})
    assert missing.status_code == 404
    assert "That document could not be found" in \
        missing.json()["detail"]
    assert "Artifact" not in missing.json()["detail"]

    bogus = client.post(f"/api/artifacts/{art_id}/export",
                        headers=headers,
                        json={"format": "docx",
                              "tracked_from_revision_id": "ver-nope"})
    # Sheet type refuses tracked first, in plain words either way.
    assert bogus.status_code in (404, 422)
    assert "Artifact" not in bogus.json()["detail"]


def test_frontend_export_plain_states():
    hub = (_ROOT / "mainfiles/frontend/js/features/create/hub.js") \
        .read_text(encoding="utf-8")
    diff = (_ROOT / "mainfiles/frontend/js/features/create/"
            "revision_diff.js").read_text(encoding="utf-8")
    assert "Exporting…" in hub and "aria-busy" in hub
    assert "Nothing was downloaded" in hub
    assert "exportNoteText(res)" in hub
    assert "decodeURIComponent(raw)" in diff
    assert "Preparing the Word file…" in diff
    assert "Nothing was downloaded" in diff


def test_docs_current_to_batch105():
    # Suite Y1 re-pin: per-batch doc literals expired at the
    # development-one freeze (deleted batch records are history,
    # never re-added). Durable current-truth invariants only.
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    def read(rel):
        return (root / rel).read_text(encoding="utf-8")
    state = read("docs/planning/CURRENT_STATE.md")
    assert "development-one" in state
    assert "729 Implemented / 4 Partially / 0 Not implemented of 733" in state
    assert "454,508 / 455,000" in state
    assert "No push" in state and "no ZIP" in state
    index = read("docs/README.md")
    assert "729 Implemented / 4 Partially" in index
    assert "planning/CURRENT_STATE.md" in index
    assert "Where things live" in index
    links = read("docs/planning/ALL_GIVEN_LINKS.md")
    nums = [int(n) for n in re.findall(r"^\|\s*(\d+)\s*\|", links, re.M)]
    assert nums == list(range(1, 123))
    for rel in ("README.md", "ARCHITECTURE.md",
                "docs/planning/HANDOVER.md"):
        assert "Sangam" in read(rel), rel
