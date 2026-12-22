"""P51B107-F features/documents + docs/structure + tabs/journeys.

Skills document generate/edit plain errors, probed first at base
2224be789 (the honest-remaining item P51B106-F recorded): an
unsupported format was echoed back unbounded (5,089 chars for a
5,000-char format), a bad edit payload answered in
"document_b64 is not valid base64" jargon, corrupt XML inside a
docx/xlsx escaped as a raw ParseError (route 500), and a blank
generate request downloaded a blank invented-"Document" /
"Untitled" file with success. Docs re-based to batches 1-106 /
2224be789 / 1,019 MD. Tabs/journeys live results are in
P51B107-F.md.
"""
import base64
import io
import json
import os
import re
import sys
import zipfile
from collections import Counter
from pathlib import Path

import pytest

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _zip_bytes(parts):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, data in parts.items():
            zf.writestr(name, data)
    return buf.getvalue()


def test_unsupported_format_plain_no_echo():
    from backend.skills.docgen import edit_document, generate_document

    long_fmt = "x" * 5000
    with pytest.raises(ValueError) as gen:
        generate_document(long_fmt, "T",
                          sections=[{"heading": "H", "body": "B"}])
    assert long_fmt not in str(gen.value)
    assert len(str(gen.value)) < 200
    assert "docx, xlsx, pptx, pdf, md, txt, html and csv" \
        in str(gen.value)
    with pytest.raises(ValueError) as edit:
        edit_document(long_fmt, b"hi", "a", "b")
    assert long_fmt not in str(edit.value)
    assert len(str(edit.value)) < 220
    assert "cannot be edited here" in str(edit.value)


def test_blank_generate_refused_real_content_still_makes():
    from backend.skills.docgen import generate_document

    for fmt in ("md", "txt", "html", "csv", "docx", "xlsx",
                "pptx", "pdf"):
        with pytest.raises(ValueError, match="nothing to put"):
            generate_document(fmt, "", sections=[], rows=[])
        with pytest.raises(ValueError, match="nothing to put"):
            generate_document(fmt, "  ",
                              sections=[{"heading": " ", "body": ""}],
                              rows=[["", " "]])
    # A title alone, words alone and a table alone are real.
    assert b"My Title" in generate_document("md", "My Title")
    assert b"hello" in generate_document(
        "txt", "", sections=[{"body": "hello"}])
    assert b"42" in generate_document("csv", "", rows=[[42]])
    assert generate_document("docx", "T", sections=[]).startswith(b"PK")


def test_edit_plain_states_not_raw_errors():
    from backend.skills.docgen import edit_document, generate_document

    docx = generate_document("docx", "T",
                             sections=[{"heading": "H", "body": "Hello"}])
    edited, count = edit_document("docx", docx, "Hello", "Goodbye")
    assert count == 1 and edited.startswith(b"PK")

    cases = [
        (("docx", docx, "", "x"), "Type the words to find"),
        (("txt", b"", "a", "b"), "document is empty"),
        (("pdf", b"%PDF", "a", "b"), "cannot be changed in place"),
        (("docx", b"not a zip", "a", "b"),
         "could not be read as this kind"),
        (("docx", _zip_bytes({"x.txt": "hi"}), "a", "b"),
         "does not look like this kind"),
        (("xlsx", _zip_bytes({"x.txt": "hi"}), "a", "b"),
         "does not look like an Excel"),
        (("txt", b"\xff\xfe", "a", "b"), "could not be read as plain"),
        # Corrupt XML inside the zip: plain ValueError, never a
        # raw ParseError escaping the route as a 500.
        (("docx", _zip_bytes({"word/document.xml": "<w:document><x"}),
          "a", "b"), "could not be read for editing"),
        (("xlsx", _zip_bytes({"xl/workbook.xml": "<x/>",
                              "xl/worksheets/sheet1.xml": "<bad"}),
          "a", "b"), "could not be read for editing"),
        (("docx", _zip_bytes({"word/document.xml":
                              '<?xml version="1.0"?>'
                              '<!DOCTYPE x [<!ENTITY e "boom">]>'
                              '<w:document xmlns:w="http://schemas.'
                              'openxmlformats.org/wordprocessingml/'
                              '2006/main"><w:p><w:r><w:t>&e;</w:t>'
                              "</w:r></w:p></w:document>"}),
          "boom", "b"), "could not be read for editing"),
    ]
    for args, words in cases:
        with pytest.raises(ValueError, match=re.escape(words)):
            edit_document(*args)


def test_skills_document_api_plain_states(tmp_path, monkeypatch):
    import asyncio

    import backend.models  # noqa: F401
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/p51b107f.db")
    reset_engine_for_testing()

    async def _create():
        async with get_engine().begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create())
    client = TestClient(create_app())
    creds = {"username": "p51b107f_user", "password": "StrongPass123!"}
    data = client.post("/api/auth/register", json=creds).json()
    headers = {"Authorization": f"Bearer {data['access_token']}",
               "X-CSRF-Token": data["csrf_token"]}

    long_fmt = "x" * 5000
    bad = client.post("/api/skills/documents/generate", headers=headers,
                      json={"format": long_fmt, "title": "T",
                            "content": "words"})
    assert bad.status_code == 400
    assert long_fmt not in bad.json()["detail"]
    assert "Nothing was downloaded" in bad.json()["detail"]

    blank = client.post("/api/skills/documents/generate",
                        headers=headers, json={"format": "md"})
    assert blank.status_code == 400
    assert "nothing to put in this document" in blank.json()["detail"]
    assert "Nothing was downloaded" in blank.json()["detail"]

    made = client.post("/api/skills/documents/generate",
                       headers=headers,
                       json={"format": "md", "title": "Notes",
                             "content": "hello world"})
    assert made.status_code == 200, made.text
    assert b"hello world" in made.content

    bad_b64 = client.post(
        "/api/skills/documents/edit", headers=headers,
        json={"format": "docx", "document_b64": "!!!not-base64!!!",
              "find": "a", "replace": "b"})
    assert bad_b64.status_code == 422
    detail = bad_b64.json()["detail"]
    assert "document_b64" not in detail and "base64" not in detail
    assert "could not be read" in detail
    assert "Nothing was changed or downloaded" in detail

    bad_edit_fmt = client.post(
        "/api/skills/documents/edit", headers=headers,
        json={"format": long_fmt,
              "document_b64": base64.b64encode(b"hi").decode(),
              "find": "a", "replace": "b"})
    assert bad_edit_fmt.status_code == 400
    assert long_fmt not in bad_edit_fmt.json()["detail"]

    corrupt = client.post(
        "/api/skills/documents/edit", headers=headers,
        json={"format": "docx",
              "document_b64": base64.b64encode(_zip_bytes(
                  {"word/document.xml": "<w:document><x"})).decode(),
              "find": "a", "replace": "b"})
    assert corrupt.status_code == 400, corrupt.text
    assert "could not be read for editing" in corrupt.json()["detail"]

    edited = client.post(
        "/api/skills/documents/edit", headers=headers,
        json={"format": "md",
              "document_b64": base64.b64encode(made.content).decode(),
              "find": "world", "replace": "Sangam"})
    assert edited.status_code == 200, edited.text
    assert edited.headers.get("x-sangam-replacements") == "1"
    assert b"hello Sangam" in edited.content


def test_docs_current_to_batch106():
    def read(rel):
        return (_ROOT / rel).read_text(encoding="utf-8")
    for rel in ("README.md", "docs/README.md",
                "docs/planning/HANDOVER.md", "ARCHITECTURE.md"):
        text = read(rel)
        assert "2224be789" in text, rel
        assert "f4a91e535" in text, rel  # batch-105 seam
        assert "43819186e" in text, rel  # batch-104 seam
        assert "729" in text and "4 Partial" in text, rel
    assert "batches 1–106 merged" in read("README.md")
    assert "1,509" in read("README.md")
    assert "3,862 commits" in read("ARCHITECTURE.md")
    assert "449,081" in read("ARCHITECTURE.md")
    index = read("docs/README.md")
    assert "1,019 tracked" in index and "1,014 tracked" in index
    assert "| `docs/planning/` | 908 |" in index
    assert "903 → 908" in index
    assert "899 → 903" in index
    links = read("docs/planning/ALL_GIVEN_LINKS.md")
    nums = [int(n) for n in re.findall(r"^\|\s*(\d+)\s*\|",
                                       links, re.M)]
    assert nums == list(range(1, 123))
    assert "count stays 122" in links
    assert "2224be789" in links
    assert "batches 19–106" in links
    rows = json.loads(read(
        "docs/planning/FEATURE_TRACEABILITY.json"))
    assert Counter(r["observed_status"] for r in rows) == {
        "Implemented": 729, "Partially implemented": 4}
