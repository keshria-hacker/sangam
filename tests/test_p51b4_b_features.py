"""P51 batch4 agent B: features working depth, new defects only.

Probed customer journeys across documents/office, automation,
image/audio/video/design, research, email/calendar/tasks,
import/export and analyze (no model). Calendar recurrence/timezone,
research pre-run states, email drafts, import guards and media
content checks already fail plainly; the defects fixed here:

- Hindi analyze: summarize returned an EMPTY summary with success
  (ASCII-only words, no danda sentence split), the same sentence
  repeated was picked again and again, and ₹/Rs/lakh money plus
  "10% है" extracted as nothing.
- Office integrity: control bytes made invalid XML Word/Excel
  refuse whole, a lone surrogate crashed generation raw, xlsx
  NaN/Infinity wrote <v>nan</v>, a >32,767-char cell would be
  silently truncated by Excel, a long pptx section / 200 rows
  overflowed one invisible slide, CSV turned the number -5 into
  guarded text, Hindi HTML declared lang="en" and collapsed line
  breaks, markdown titles injected headings.
- Document edit silently missed headers/footers/footnotes,
  speaker notes, slides past 99 and inline-string spreadsheet
  cells (and errored on sheets with no sharedStrings); a newline
  in the replacement was not a real break.
- A Hindi upload filename became "___________.png" everywhere
  (media, files, rename, external import).
"""
from __future__ import annotations

import io
import os
import sys
import zipfile
from pathlib import Path

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _client(tmp_path, monkeypatch):
    import asyncio

    from backend.config import settings
    from backend.database import (
        Base, _register_models, get_engine, reset_engine_for_testing)
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(
        settings, "DATABASE_URL",
        f"sqlite+aiosqlite:///{tmp_path / 'p51b4b.db'}")
    reset_engine_for_testing()

    async def _mk():
        _register_models()
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_mk())
    return TestClient(create_app())


def _auth(client, username="p51b4b_user"):
    r = client.post("/api/auth/register", json={
        "username": username, "password": "StrongPass123!"})
    assert r.status_code in (200, 201), r.text
    data = r.json()
    client.cookies.clear()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _rezip(data: bytes, extra: dict) -> bytes:
    zin = zipfile.ZipFile(io.BytesIO(data))
    items = {n: zin.read(n) for n in zin.namelist()}
    items.update(extra)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zout:
        for name, content in items.items():
            zout.writestr(name, content)
    return buf.getvalue()


def test_hindi_analyze_summarize_and_entities():
    from backend.document_capability import extract_entities, summarize

    hindi = ("संगम एक उपयोगी ऐप है। यह हिंदी में काम करता है। "
             "कीमत ₹500 है और छूट 10% है। संगम दस्तावेज़ बनाता है। ") * 3
    result = summarize(hindi)
    assert result["summary"], "Hindi summary must not be empty"
    assert "संगम" in result["summary"]
    # The same sentence repeated is picked once, not five times.
    assert summarize("Hello world. " * 10)["sentences"] == ["Hello world."]

    found = extract_entities(
        "कीमत ₹1,00,000 है, Rs 2,500 और 1.5 lakh, छूट 10% है")
    assert "₹1,00,000" in found["money"]
    assert "Rs 2,500" in found["money"]
    assert "1.5 lakh" in found["money"]
    assert found["percentages"] == ["10%"]


def test_office_files_survive_bad_characters_and_numbers():
    import xml.etree.ElementTree as ET

    import pytest
    from backend.skills.docgen import generate_document

    for fmt in ("docx", "xlsx", "pptx"):
        data = generate_document(
            fmt, "Bad\x00Title\x0b",
            sections=[{"heading": "H\x01", "body": "a\x00b \ud800 lone"}])
        zin = zipfile.ZipFile(io.BytesIO(data))
        for name in zin.namelist():
            if name.endswith(".xml"):
                ET.fromstring(zin.read(name))  # valid XML, not refused
    for fmt in ("html", "md", "txt", "csv"):
        generate_document(fmt, "T\ud800", sections=[{"body": "x\x00y"}])

    # NaN/Infinity stay visible as words, never <v>nan</v>.
    data = generate_document(
        "xlsx", "T", rows=[[float("nan")], [float("inf")], [-5]])
    zin = zipfile.ZipFile(io.BytesIO(data))
    sheet = zin.read("xl/worksheets/sheet1.xml").decode()
    shared = zin.read("xl/sharedStrings.xml").decode()
    assert "<v>nan</v>" not in sheet and "<v>inf</v>" not in sheet
    assert "nan" in shared and "inf" in shared
    assert "<v>-5</v>" in sheet

    # Past Excel's per-cell limit: plain refusal, no silent truncation.
    with pytest.raises(ValueError, match="32,767"):
        generate_document("xlsx", "T", rows=[["x" * 40000]])

    # CSV: a real negative number stays a number; word formulas guard.
    csv_text = generate_document(
        "csv", "T", rows=[["item", -5], ["x", "-5"]]).decode("utf-8-sig")
    assert "item,-5" in csv_text
    assert "x,'-5" in csv_text


def test_pptx_long_section_and_rows_paginate():
    from backend.skills.docgen import generate_document

    data = generate_document(
        "pptx", "Deck",
        sections=[{"heading": "Long",
                   "body": " ".join(f"w{i}" for i in range(2000))}])
    zin = zipfile.ZipFile(io.BytesIO(data))
    slides = [n for n in zin.namelist()
              if n.startswith("ppt/slides/slide") and n.endswith(".xml")]
    assert len(slides) > 10
    everything = b"".join(zin.read(n) for n in slides)
    assert b"w1999" in everything and b"(continued)" in everything

    data = generate_document(
        "pptx", "Rows", rows=[[f"r{i}", "v"] for i in range(200)])
    zin = zipfile.ZipFile(io.BytesIO(data))
    slides = [n for n in zin.namelist()
              if n.startswith("ppt/slides/slide") and n.endswith(".xml")]
    assert len(slides) >= 17
    assert b"r199" in b"".join(zin.read(n) for n in slides)


def test_html_hindi_language_breaks_and_md_headings():
    from backend.skills.docgen import generate_document

    html = generate_document(
        "html", "रिपोर्ट",
        sections=[{"body": "नमस्ते\nदूसरी लाइन"}]).decode()
    assert '<html lang="hi">' in html
    assert "नमस्ते<br>दूसरी लाइन" in html

    md = generate_document(
        "md", "Title\n# Injected",
        sections=[{"heading": "H\n## Evil", "body": "x"}]).decode()
    assert md.startswith("# Title # Injected")
    assert "\n## Evil" not in md


def test_edit_reaches_headers_notes_and_inline_cells():
    from backend.skills.docgen import edit_document, generate_document

    w = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    docx = generate_document(
        "docx", "Report", sections=[{"heading": "H", "body": "Hello world"}])
    docx = _rezip(docx, {
        "word/header1.xml": (
            f'<?xml version="1.0"?><w:hdr xmlns:w="{w}"><w:p><w:r>'
            "<w:t>Hello header</w:t></w:r></w:p></w:hdr>"),
        "word/footnotes.xml": (
            f'<?xml version="1.0"?><w:footnotes xmlns:w="{w}">'
            "<w:footnote><w:p><w:r><w:t>Hello note</w:t></w:r></w:p>"
            "</w:footnote></w:footnotes>"),
    })
    out, count = edit_document("docx", docx, "Hello", "Namaste")
    zin = zipfile.ZipFile(io.BytesIO(out))
    assert count == 3
    assert b"Namaste header" in zin.read("word/header1.xml")
    assert b"Namaste note" in zin.read("word/footnotes.xml")

    # A newline in the replacement is a real break in Word.
    out, _ = edit_document("docx", docx, "Hello world", "Line1\nLine2")
    document = zipfile.ZipFile(io.BytesIO(out)).read(
        "word/document.xml").decode()
    assert "Line1" in document and "<w:br" in document
    assert "Line1\nLine2" not in document

    p = "http://schemas.openxmlformats.org/presentationml/2006/main"
    a = "http://schemas.openxmlformats.org/drawingml/2006/main"
    pptx = generate_document(
        "pptx", "T", sections=[{"heading": "Hello", "body": "x"}])
    pptx = _rezip(pptx, {
        "ppt/notesSlides/notesSlide1.xml": (
            f'<?xml version="1.0"?><p:notes xmlns:p="{p}" xmlns:a="{a}">'
            "<p:cSld><p:spTree><p:sp><p:txBody><a:p><a:r>"
            "<a:t>Hello notes</a:t></a:r></a:p></p:txBody></p:sp>"
            "</p:spTree></p:cSld></p:notes>"),
    })
    out, count = edit_document("pptx", pptx, "Hello", "Namaste")
    zin = zipfile.ZipFile(io.BytesIO(out))
    assert count == 2
    assert b"Namaste notes" in zin.read("ppt/notesSlides/notesSlide1.xml")

    # Inline-string cells, and a sheet with no sharedStrings part.
    xlsx = generate_document("xlsx", "T", rows=[["Hello"]])
    zin = zipfile.ZipFile(io.BytesIO(xlsx))
    sheet = zin.read("xl/worksheets/sheet1.xml").decode().replace(
        '<c r="A2" t="s"><v>1</v></c>',
        '<c r="A2" t="inlineStr"><is><t>Hello inline</t></is></c>')
    xlsx = _rezip(xlsx, {"xl/worksheets/sheet1.xml": sheet})
    out, count = edit_document("xlsx", xlsx, "Hello inline", "Namaste")
    assert count == 1
    assert b"Namaste" in zipfile.ZipFile(
        io.BytesIO(out)).read("xl/worksheets/sheet1.xml")

    zin = zipfile.ZipFile(io.BytesIO(xlsx))
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zout:
        for name in zin.namelist():
            if name != "xl/sharedStrings.xml":
                zout.writestr(name, zin.read(name))
    out, count = edit_document("xlsx", buf.getvalue(), "Hello inline", "Hi")
    assert count == 1  # no sharedStrings is fine, not an error


def test_hindi_filenames_survive_uploads(tmp_path, monkeypatch):
    from backend.media_store import safe_media_filename

    assert safe_media_filename("मेरी तस्वीर.png") == "मेरी_तस्वीर.png"
    assert safe_media_filename("../../etc/passwd") == "passwd"
    assert safe_media_filename("...") == "file.bin"

    client = _client(tmp_path, monkeypatch)
    headers = _auth(client)
    # A real 1x1 PNG through the media door keeps its Hindi name.
    import base64

    png = base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8"
        "Xw8AAwMCAO+ip1sAAAAASUVORK5CYII=")
    r = client.post(
        "/api/media/upload", headers=headers,
        files={"file": ("मेरी तस्वीर.png", png, "image/png")})
    assert r.status_code == 200, r.text
    assert r.json()["filename"] == "मेरी_तस्वीर.png"

    # And through the files door (documents), plus a Hindi rename.
    r = client.post(
        "/api/files", headers=headers,
        files={"file": ("मेरी रिपोर्ट.txt", "नमस्ते दुनिया".encode(),
                        "text/plain")})
    assert r.status_code == 200, r.text
    assert r.json()["filename"] == "मेरी_रिपोर्ट.txt"
    file_id = r.json()["file_id"]
    r = client.patch(
        f"/api/files/{file_id}", headers=headers,
        json={"filename": "नई रिपोर्ट.txt"})
    assert r.status_code == 200, r.text
    assert r.json()["filename"] == "नई_रिपोर्ट.txt"


def test_analyze_endpoint_hindi_summary(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    headers = _auth(client, "p51b4b_analyze")
    hindi = ("संगम एक उपयोगी ऐप है। यह हिंदी में काम करता है। "
             "कीमत ₹500 है। संगम दस्तावेज़ बनाता है। ") * 3
    r = client.post("/api/documents/summarize", headers=headers,
                    json={"text": hindi})
    assert r.status_code == 200, r.text
    assert r.json()["summary"]
    assert "संगम" in r.json()["summary"]
