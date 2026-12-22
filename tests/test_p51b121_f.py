"""P51B121-F document export plain re-probe + docs (retry of 120-F).

Re-probed first at base 4faeaf439: wrong format, poster, handout
for a document, empty document/sheet/deck, huge content and
damaged sheet JSON were already refused plainly with no echo
(holds), and the API already answers wrong JSON types with
"Content must be text." But a damaged deck (marker present,
JSON unreadable) exported the raw damaged JSON as slide words
with success, a lone surrogate crashed the exporter raw
(AttributeError/UnicodeEncodeError class, incl. escaped inside
sheet/deck JSON), separator/control-only code/html/diagram/
chart/design/react/figure exported a blank/0-byte file with
success, a huge inline title bloated the exported HTML, and
wrong Python types crashed raw. Docs re-based to batches
1-120 / 4faeaf439. Tabs/journeys live results are in
P51B121-F.md.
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
           "surrogates not allowed", "codec can't encode")


def _plain(message):
    assert message and message.endswith("."), message
    for word in _JARGON:
        assert word not in message, (word, message)
    return message


def test_document_export_plain_states_unit():
    from backend.document_export import (
        DocumentExportError,
        export_document,
        export_tracked_docx,
    )
    from backend.slide_deck import SlideDeckError, is_deck_content, validate_deck_content

    def refused(call):
        try:
            call()
        except DocumentExportError as exc:
            return _plain(str(exc))
        raise AssertionError(call)  # pragma: no cover - accepted

    # Damaged deck refused plainly, never exported raw; markdown
    # slides and a real deck still export.
    damaged = '{"sangam_slides":1,"slides":[SECRETXYZ]}'
    assert is_deck_content(damaged)
    for fmt in ("pptx", "pdf", "txt", "handout"):
        refused(lambda fmt=fmt: export_document(
            "T", damaged, "slides", fmt))
    try:
        validate_deck_content(damaged)
    except SlideDeckError as exc:
        _plain(str(exc))
    else:  # pragma: no cover - damaged deck saved
        raise AssertionError("damaged deck validated")
    assert export_document("T", "# One\n- a", "slides",
                           "txt").data == b"One\na"
    deck = json.dumps({"sangam_slides": 1, "slides": [
        {"blocks": [{"kind": "text", "text": "hi"}]}]})
    assert export_document("T", deck, "slides", "txt").data == b"hi"
    # Damaged characters plain, no echo, incl. escaped inside
    # sheet/deck JSON and in the title / tracked versions.
    refused(lambda: export_document(
        "T", "Hello \ud800SECRETXYZ", "doc", "txt"))
    refused(lambda: export_document(
        "T\ud800", "Hello", "doc", "html"))
    sheet = json.dumps({"sangam_sheet": 1, "sheets": [
        {"name": "S", "cells": {"A1": {"v": "a\ud800b"}}}]})
    refused(lambda: export_document("T", sheet, "sheet", "csv"))
    bad_deck = json.dumps({"sangam_slides": 1, "slides": [
        {"blocks": [{"kind": "text", "text": "a\ud800b"}]}]})
    refused(lambda: export_document("T", bad_deck, "slides", "txt"))
    refused(lambda: export_tracked_docx("T", "old \ud800", "new"))
    # Empty: separator/control-only every non-sheet type plain;
    # a sheet cell holding "---" is a real value and exports.
    for typ in ("doc", "spec", "slides", "code", "html", "diagram",
                "chart", "design", "react", "figure"):
        refused(lambda typ=typ: export_document(
            "T", "---", typ, "txt"))
        refused(lambda typ=typ: export_document(
            "T", "\x00\x01\x02", typ, "txt"))
    assert export_document("T", "---", "sheet", "txt").data == b"---"
    refused(lambda: export_tracked_docx("T", "\x00\x01", "\x02"))
    # Huge: content and tracked already plain (holds); a huge
    # inline title is bounded like a stored title, not bloating.
    refused(lambda: export_document("T", "x" * 500_001, "doc", "txt"))
    html = export_document("T" * 100_000, "Hello", "doc", "html")
    assert len(html.data) < 1_000
    # Wrong type plain, no echo: format, content, title, poster,
    # handout for a document.
    refused(lambda: export_document("T", "Hello", "doc", "SECRETXYZ"))
    refused(lambda: export_document("T", "Hello", "doc", 123))
    refused(lambda: export_document("T", 123, "doc", "txt"))
    refused(lambda: export_document(123, "Hello", "doc", "txt"))
    refused(lambda: export_document("T", "Hello", "poster", "pdf"))
    refused(lambda: export_document("T", "Hello", "doc", "handout"))
    # Valid shapes unchanged.
    assert export_document("T", "Hello world", "doc",
                           "txt").data == b"Hello world"
    assert export_document("t", "hello\x00world", "document",
                           "docx").data[:2] == b"PK"


def test_document_export_api_plain_states(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import (
        Base,
        get_engine,
        reset_engine_for_testing,
    )
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/p51b121f.db")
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
        json={"username": "p51b121f_user",
              "password": "StrongPass123!"}).json()
    headers = {"Authorization": f"Bearer {data['access_token']}",
               "X-CSRF-Token": data["csrf_token"]}

    def refused(response, status=422):
        assert response.status_code == status, response.text
        _plain(response.json()["detail"])
        return response

    made = client.post("/api/artifacts", headers=headers, json={
        "title": "Doc", "type": "doc", "content": "Hello world"})
    assert made.status_code == 201, made.text
    aid = made.json()["id"]
    ok = client.post(f"/api/artifacts/{aid}/export", headers=headers,
                     json={"format": "txt"})
    assert ok.status_code == 200 and ok.content == b"Hello world"
    # Wrong format / wrong JSON type / empty / huge: plain, no echo.
    for payload in ({"format": "SECRETXYZ"}, {"format": 123},
                    {"format": "txt", "content": 123},
                    {"format": "txt", "content": ["SECRETXYZ"]},
                    {"format": "txt", "title": 123},
                    {"format": "txt", "content": "---"},
                    {"format": "txt", "content": "x" * 500_001}):
        refused(client.post(f"/api/artifacts/{aid}/export",
                            headers=headers, json=payload))
    # Damaged deck cannot be saved, and inline damaged deck
    # content cannot be exported raw.
    slides = client.post("/api/artifacts", headers=headers, json={
        "title": "Slides", "type": "slides",
        "content": "# One\n- a"})
    assert slides.status_code == 201, slides.text
    sid = slides.json()["id"]
    damaged = '{"sangam_slides":1,"slides":[SECRETXYZ]}'
    refused(client.post("/api/artifacts", headers=headers, json={
        "title": "Bad", "type": "slides", "content": damaged}))
    refused(client.post(f"/api/artifacts/{sid}/export",
                        headers=headers,
                        json={"format": "pptx", "content": damaged}))
    kept = client.post(f"/api/artifacts/{sid}/export",
                       headers=headers, json={"format": "txt"})
    assert kept.status_code == 200 and kept.content == b"One\na"


def test_docs_current_to_batch120():
    def read(rel):
        return (_ROOT / rel).read_text(encoding="utf-8")
    for rel in ("README.md", "docs/README.md",
                "docs/planning/HANDOVER.md", "ARCHITECTURE.md"):
        text = read(rel)
        assert "4faeaf439" in text, rel
        assert "d797f086e" in text, rel  # batch-119 seam, history
        assert "c5b8ae14f" in text, rel  # batch-118 seam, history
        assert "729" in text and "4 Partial" in text, rel
        assert "450,547" in text, rel
    assert "batches 1–120 merged" in read("README.md")
    assert "1,572" in read("README.md")
    assert "4,012 commits" in read("ARCHITECTURE.md")
    assert "4,453 B headroom" in read("ARCHITECTURE.md")
    index = read("docs/README.md")
    assert "1,094 tracked" in index and "1,083 tracked" in index
    assert "| `docs/planning/` | 1,011 |" in index
    assert "972 → 983" in index
    assert "966 → 972" in index
    links = read("docs/planning/ALL_GIVEN_LINKS.md")
    nums = [int(n) for n in re.findall(r"^\|\s*(\d+)\s*\|",
                                       links, re.M)]
    assert nums == list(range(1, 123))
    assert "count stays 122" in links
    assert "4faeaf439" in links
    assert "batches 19–125" in links
    rows = json.loads(read(
        "docs/planning/FEATURE_TRACEABILITY.json"))
    assert Counter(r["observed_status"] for r in rows) == {
        "Implemented": 729, "Partially implemented": 4}
