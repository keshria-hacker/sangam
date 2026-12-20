"""P51 batch3 agent B: features working depth, new defects only.

Probed customer journeys across documents/office, automation/
workflows, image/audio/video/design, research, email/calendar/tasks
and import/export with wrong-shape inputs and Hindi names/content.
Calendar, email drafts, research planning, automation creation and
the import guards already fail plainly; the defects fixed here were
all silent loss in documents:

- Hindi PDF text became "????" (latin-1 Helvetica) and a long PDF
  was silently cut to one page. Embedded Inter/Devanagari fonts,
  measured wrapping, every page kept, plain refusal for characters
  the fonts lack. Artifact PDF export shares the renderer.
- A plain ``content`` string, ".pdf"/"markdown" format spellings,
  title/text section keys, rows sent to prose formats and sections
  sent to a spreadsheet were all dropped with a success status.
- xlsx numbers landed as text (SUM did nothing), None became the
  word "None", column refs broke past ZZ.
- pptx crammed every section onto one overflowing slide.
- docx raw newlines/edge spaces were not real breaks/preserved.
- Nested CSV cells printed Python reprs.
"""
from __future__ import annotations

import io
import os
import sys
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
        f"sqlite+aiosqlite:///{tmp_path / 'p51b3b.db'}")
    reset_engine_for_testing()

    async def _mk():
        _register_models()
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_mk())
    return TestClient(create_app())


def _auth(client, username="p51b3b_user"):
    r = client.post("/api/auth/register", json={
        "username": username, "password": "StrongPass123!"})
    assert r.status_code in (200, 201), r.text
    data = r.json()
    client.cookies.clear()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def test_hindi_pdf_renders_extracts_and_keeps_every_page():
    from backend.skills.docgen import generate_document
    from pypdf import PdfReader

    data = generate_document(
        "pdf", "मेरी रिपोर्ट २०२६",
        sections=[{"heading": "परिचय",
                   "body": "नमस्ते दुनिया। कीमत ₹500 है।"}])
    reader = PdfReader(io.BytesIO(data))
    text = reader.pages[0].extract_text()
    assert "?" not in text
    assert "नमस्ते" in text and "₹500" in text and "२०२६" in text

    long_data = generate_document(
        "pdf", "Long",
        sections=[{"heading": "H",
                   "body": " ".join(f"word{i}" for i in range(3000))}])
    reader = PdfReader(io.BytesIO(long_data))
    assert len(reader.pages) > 1
    assert "word2999" in "".join(
        page.extract_text() or "" for page in reader.pages)


def test_pdf_unshowable_character_refuses_plainly_not_question_marks():
    import pytest
    from backend.skills.docgen import generate_document

    with pytest.raises(ValueError, match="will not replace them"):
        generate_document("pdf", "Emoji 📄",
                          sections=[{"body": "hello"}])


def test_artifact_pdf_export_keeps_hindi():
    from backend.document_export import export_document
    from pypdf import PdfReader

    result = export_document(
        "रिपोर्ट", "# शीर्षक\n\nनमस्ते दुनिया, कीमत ₹500।",
        "document", "pdf")
    text = PdfReader(io.BytesIO(result.data)).pages[0].extract_text()
    assert "नमस्ते" in text and "?" not in text


def test_no_silent_loss_shapes_content_format_aliases_and_rows():
    from backend.skills.docgen import generate_document

    # ".pdf" / "markdown" spellings and title/text section keys.
    md = generate_document(
        "markdown", "T",
        sections=[{"title": "Head", "text": "Body words"}]).decode()
    assert "## Head" in md and "Body words" in md
    assert generate_document(".txt", "T",
                             sections=["plain string section"])
    # Rows sent to a prose format are kept; sections sent to a
    # spreadsheet are kept.
    txt = generate_document("txt", "T", rows=[["नाम", 90]]).decode()
    assert "नाम\t90" in txt
    from openpyxl import load_workbook

    wb = load_workbook(io.BytesIO(generate_document(
        "xlsx", "T", rows=[["a", 1]],
        sections=[{"heading": "Note", "body": "हिंदी टिप्पणी"}])))
    values = [c.value for row in wb.active.iter_rows() for c in row]
    assert "हिंदी टिप्पणी" in values


def test_xlsx_numbers_stay_numbers_and_wide_sheets_work():
    from backend.skills.docgen import generate_document
    from openpyxl import load_workbook

    wb = load_workbook(io.BytesIO(generate_document(
        "xlsx", "Scores",
        rows=[["  spaced  ", 42, 1.5, True, None, "=SUM(A1)"],
              list(range(60))])))
    ws = wb.active
    row = list(ws.iter_rows(min_row=2, max_row=2))[0]
    assert row[0].value == "  spaced  "
    assert row[1].value == 42 and row[1].data_type == "n"
    assert row[2].value == 1.5
    assert row[3].value is True
    assert row[4].value is None
    # A formula-looking word stays a word, never a formula.
    assert row[5].value == "=SUM(A1)" and row[5].data_type == "s"
    wide = list(ws.iter_rows(min_row=3, max_row=3))[0]
    assert wide[59].value == 59


def test_pptx_one_slide_per_section_and_docx_real_breaks():
    from backend.skills.docgen import generate_document
    from docx import Document
    from pptx import Presentation

    prs = Presentation(io.BytesIO(generate_document(
        "pptx", "Deck",
        sections=[{"heading": f"S{i}", "body": "b"}
                  for i in range(20)])))
    assert len(prs.slides) == 20

    doc = Document(io.BytesIO(generate_document(
        "docx", "T",
        sections=[{"heading": "H",
                   "body": "line1\nline2\n\n  indented  "}])))
    texts = [p.text for p in doc.paragraphs]
    assert any("line1" in t and "line2" in t for t in texts)
    import zipfile

    xml = zipfile.ZipFile(io.BytesIO(generate_document(
        "docx", "T", sections=[{"body": "a\nb"}]))).read(
            "word/document.xml").decode()
    assert "<w:br/>" in xml and 'xml:space="preserve"' in xml


def test_csv_nested_cells_are_json_not_python_repr():
    from backend.skills.docgen import generate_document

    text = generate_document(
        "csv", "T", rows=[[{"a": "हिंदी"}, [1, 2]]]).decode("utf-8-sig")
    # CSV quoting doubles the JSON quotes; the cell itself is JSON.
    assert '{""a"": ""हिंदी""}' in text
    assert "{'a'" not in text


def test_document_endpoint_content_field_and_hindi_pdf(tmp_path,
                                                        monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    # The natural ask: format + title + content. Used to return an
    # empty file with success.
    r = client.post("/api/skills/documents/generate", headers=h, json={
        "format": ".txt", "title": "नोट", "content": "मेरी सामग्री"})
    assert r.status_code == 200, r.text
    assert "मेरी सामग्री" in r.content.decode()
    r = client.post("/api/skills/documents/generate", headers=h, json={
        "format": "pdf", "title": "मेरी रिपोर्ट",
        "content": "नमस्ते दुनिया।"})
    assert r.status_code == 200, r.text
    from pypdf import PdfReader

    text = PdfReader(io.BytesIO(r.content)).pages[0].extract_text()
    assert "नमस्ते" in text and "?" not in text


def test_calendar_email_research_automation_plain_states(tmp_path,
                                                         monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    # Calendar: Hindi event exports and re-imports; bad shapes plain.
    r = client.post("/api/calendar/events", headers=h, json={
        "title": "बैठक", "starts_at": "2026-12-21T10:00:00+05:30",
        "ends_at": "2026-12-21T11:00:00+05:30"})
    assert r.status_code == 201, r.text
    ics = client.get("/api/calendar/export.ics", headers=h).text
    assert "बैठक" in ics
    r = client.post("/api/calendar/import", headers=h,
                    json={"ics_text": "not a calendar"})
    assert r.status_code == 422 and "iCalendar" in r.text
    # Email: Hindi draft kept, never auto-sent, bad Cc plain.
    r = client.post("/api/email/drafts", headers=h, json={
        "to": ["a@b.com"], "cc": ["bad"], "subject": "x", "body": "y"})
    assert r.status_code == 422
    r = client.post("/api/email/drafts", headers=h, json={
        "to": ["a@b.com"], "subject": "नमस्ते", "body": "हिंदी पत्र"})
    assert r.status_code == 201, r.text
    draft_id = r.json()["id"]
    r = client.post(f"/api/email/drafts/{draft_id}/send", headers=h,
                    json={})
    assert r.status_code == 422 and "never auto-sent" in r.text
    # Research: Hindi question plans; empty question plain.
    r = client.post("/api/research/jobs", headers=h,
                    json={"question": "भारत का इतिहास"})
    assert r.status_code == 201, r.text
    r = client.post("/api/research/jobs", headers=h,
                    json={"question": "   "})
    assert r.status_code == 422
    # Automation: Hindi name/message created disabled-by-schedule
    # semantics kept; wrong trigger plain with an example.
    r = client.post("/api/automations", headers=h, json={
        "name": "मेरा काम", "trigger": "daily@09:00", "action": "chat",
        "config": {"message": "हिंदी नोट"}})
    assert r.status_code == 201, r.text
    r = client.post("/api/automations", headers=h, json={
        "name": "x", "trigger": "manual", "action": "chat",
        "config": {"message": "hi"}})
    assert r.status_code == 422 and "0 9 * * *" in r.text
    # Import guards: garbage refused plainly, nothing half-imported.
    for path, payload in [
            ("/api/chats/import", {"chats": "nope"}),
            ("/api/quick-notes/import", {"notes": "nope"}),
            ("/api/life/import", {"data": {"tasks": "nope"}}),
            ("/api/workflows/import-bundle",
             {"bundle": {"nodes": "nope"}})]:
        r = client.post(path, headers=h, json=payload)
        assert r.status_code in (400, 422), (path, r.text)
