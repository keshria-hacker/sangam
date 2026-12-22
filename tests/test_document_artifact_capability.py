"""Document/artifact capability tests (SG-0316–SG-0328, SG-0335–SG-0345, SG-0376).

Engine tests run the pure modules directly; API tests use the sync
TestClient pattern from test_phase1_runs_artifacts.py (file-backed sqlite
per test); the SG-0325 follow-up test uses the async-client + mocked
provider pattern from test_clarification.py. Fixture data only — no live
providers, no real user files, no network (the external-import fetch is
monkeypatched; the SSRF guard is proven against loopback addresses).
"""
from __future__ import annotations

import asyncio
import json
import os
import time
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import sys

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend.artifact_capability import (  # noqa: E402
    canonical_diagram,
    chart_from_rows,
    regenerate_content,
    validate_chart_content,
    validate_react_source,
)
from backend.document_capability import (  # noqa: E402
    DocumentCapabilityError,
    build_report,
    chunk_with_provenance,
    compare_documents,
    extract_entities,
    extract_structured,
    format_citation,
    segment_document,
    split_sections,
    summarize,
    synthesize_across_files,
    validate_schema,
)

DOC_A = """# Alpha Report

The quarterly revenue was $1,250,000 on 2026-01-15. Contact finance@example.com for details. Region: North.

## Sales

Springfield sold 30750 units in the quarter. Shelbyville sold 21400 units in the quarter. Ogdenville sold 15800 units.

## Costs

Operating costs rose 12% in the quarter. Logistics costs fell 3% in the quarter.
"""

DOC_B = """# Beta Report

The quarterly revenue was $1,100,000 on 2026-04-15. Contact finance@example.com for details. Region: South.

## Sales

Springfield sold 30750 units in the quarter. Shelbyville sold 19000 units in the quarter.

## Costs

Operating costs rose 12% in the quarter. Marketing costs rose 5% in the quarter.
"""

REACT_COUNTER = """function App() {
  const [count, setCount] = useState(0);
  return (
    <div>
      <h1>Count: {count}</h1>
      <button onClick={() => setCount(count + 1)}>Increment</button>
    </div>
  );
}"""


# ---------------------------------------------------------------------------
# Engine: summarization (SG-0316)
# ---------------------------------------------------------------------------

def test_summarize_styles_are_shorter_and_verbatim():
    for style, max_sentences in (("short", 3), ("medium", 5), ("long", 8)):
        result = summarize(DOC_A, style)
        assert 0 < result["sentence_count"] <= max_sentences
        assert result["source_chars"] == len(DOC_A)
        for sentence in result["sentences"]:
            assert sentence in DOC_A  # extractive: every sentence is verbatim
        assert result["summary"]
    short = summarize(DOC_A, "short")["sentence_count"]
    medium = summarize(DOC_A, "medium")["sentence_count"]
    assert short <= medium
    bullets = summarize(DOC_A, "short", "bullets")
    assert bullets["summary"].startswith("- ")
    assert bullets["sentences"] == summarize(DOC_A, "short")["sentences"]


def test_summarize_rejects_empty_unknown_style_and_oversize():
    with pytest.raises(DocumentCapabilityError):
        summarize("   ")
    with pytest.raises(DocumentCapabilityError):
        summarize(DOC_A, "huge")
    with pytest.raises(DocumentCapabilityError):
        summarize(DOC_A, "short", "table")
    with pytest.raises(DocumentCapabilityError):
        summarize("word " * 1_100_000)  # > 2,000,000 chars


def test_large_document_summarized_in_chunks():
    paragraph = ("Springfield sold 30750 units in the quarter. "
                 "Shelbyville sold 21400 units in the quarter. "
                 "Operating costs rose 12% in the quarter. ")
    big = "# Big Report\n\n" + paragraph * 9500  # ~1.2 MB
    assert len(big) > 1_000_000
    result = summarize(big, "medium")
    assert result["chunked"] is True
    assert result["source_chars"] == len(big)
    assert 0 < result["sentence_count"] <= 5
    for sentence in result["sentences"]:
        assert sentence in big


# ---------------------------------------------------------------------------
# Engine: structured extraction (SG-0317, SG-0321)
# ---------------------------------------------------------------------------

def test_extract_entities_finds_dates_emails_money_percentages():
    entities = extract_entities(DOC_A)
    assert entities["dates"] == ["2026-01-15"]
    assert entities["emails"] == ["finance@example.com"]
    assert entities["money"] == ["$1,250,000"]
    assert entities["percentages"] == ["12%", "3%"]


def test_extract_structured_schema_fields_with_evidence_and_nulls():
    schema = {"fields": [
        {"name": "revenue", "type": "money"},
        {"name": "contact", "type": "email"},
        {"name": "report_date", "type": "date"},
        {"name": "region", "type": "text"},
        {"name": "missing_field", "type": "text"},
    ]}
    result = extract_structured(DOC_A, schema)
    assert result["fields"]["revenue"] == "$1,250,000"
    assert result["fields"]["contact"] == "finance@example.com"
    assert result["fields"]["report_date"] == "2026-01-15"
    assert result["fields"]["region"] == "North."
    assert result["fields"]["missing_field"] is None
    assert result["found"] == 4 and result["total"] == 5
    assert result["evidence"]["revenue"] and "$1,250,000" in result["evidence"]["revenue"]
    assert result["evidence"]["missing_field"] is None


def test_extract_structured_rejects_bad_schemas():
    for bad in ({}, {"fields": []}, {"fields": [{"name": "x", "type": "weird"}]},
                {"fields": [{"name": "x", "type": "text"}, {"name": "x", "type": "text"}]},
                {"fields": [{"type": "text"}]}):
        with pytest.raises(DocumentCapabilityError):
            validate_schema(bad)
    with pytest.raises(DocumentCapabilityError):
        extract_structured("", {"fields": [{"name": "x", "type": "text"}]})


# ---------------------------------------------------------------------------
# Engine: comparison + report (SG-0318, SG-0323)
# ---------------------------------------------------------------------------

def test_compare_documents_reports_common_and_unique():
    result = compare_documents(DOC_A, DOC_B, "Alpha", "Beta")
    assert 0 < result["similarity"] < 1
    assert "Springfield sold 30750 units in the quarter." in result["common_sentences"]
    assert result["common_count"] >= 2
    assert any("Ogdenville" in s for s in result["only_in_a"])
    assert any("Marketing costs" in s for s in result["only_in_b"])
    assert result["only_in_a_count"] > 0 and result["only_in_b_count"] > 0
    sales = next(row for row in result["section_overlap"] if row["section"] == "Sales")
    assert sales["best_match"] == "Sales" and sales["overlap"] > 0.5
    with pytest.raises(DocumentCapabilityError):
        compare_documents(DOC_A, " ")


def test_build_report_has_summary_sections_facts_and_comparison():
    report = build_report("Q1 review", [{"name": "Alpha", "text": DOC_A},
                                        {"name": "Beta", "text": DOC_B}])
    assert report["title"] == "Q1 review"
    assert report["markdown"].startswith("# Q1 review\n")
    assert "## Executive summary" in report["markdown"]
    assert "## Alpha" in report["markdown"] and "## Beta" in report["markdown"]
    assert "finance@example.com" in report["markdown"]  # key facts
    assert report["comparison"] is not None
    assert report["comparison"]["similarity"] == compare_documents(DOC_A, DOC_B)["similarity"]
    single = build_report("Solo", [{"name": "Alpha", "text": DOC_A}])
    assert single["comparison"] is None
    assert "## Alpha" in single["markdown"]


# ---------------------------------------------------------------------------
# Engine: cross-file synthesis + sections/pages (SG-0320, SG-0324)
# ---------------------------------------------------------------------------

def test_synthesize_across_files_cites_both_files():
    result = synthesize_across_files(
        [{"name": "Alpha", "text": DOC_A}, {"name": "Beta", "text": DOC_B}],
        "How many units did Springfield sell and what was the revenue?")
    assert result["files_covered"] == 2 and result["files_total"] == 2
    cited = {c["file"] for c in result["citations"]}
    assert cited == {"Alpha", "Beta"}
    assert "30750" in result["answer"]
    assert all(c["section"] for c in result["citations"])
    single = synthesize_across_files(
        [{"name": "Alpha", "text": DOC_A}], "What was the revenue?")
    assert single["files_covered"] == 1
    assert single["citations"][0]["file"] == "Alpha"
    empty = synthesize_across_files(
        [{"name": "Alpha", "text": DOC_A}], "What is the capital of Mars?")
    assert empty["citations"] == [] and empty["files_covered"] == 0
    with pytest.raises(DocumentCapabilityError):
        synthesize_across_files([{"name": "Alpha", "text": DOC_A}], "  ")


def test_split_sections_and_citation_format():
    sections = split_sections(DOC_A)
    assert [s["title"] for s in sections] == ["Alpha Report", "Sales", "Costs"]
    assert "Springfield" in sections[1]["text"]
    assert format_citation("alpha.pdf", 2, "Sales") == "alpha.pdf · p.2 · §Sales"
    assert format_citation("notes.txt", None, "Introduction") == "notes.txt · §Introduction"


def test_segment_document_pdf_pages_and_docx_headings(tmp_path):
    pdf_path = tmp_path / "two.pdf"
    _write_two_page_pdf(pdf_path)
    segments = segment_document(pdf_path, "pdf")
    assert {seg["page"] for seg in segments} == {1, 2}
    assert segments[0]["text"].strip().startswith("Page one")
    assert segments[1]["text"].strip().startswith("Page two")
    docx_path = tmp_path / "headed.docx"
    from docx import Document as DocxDocument

    doc = DocxDocument()
    doc.add_heading("Overview", level=1)
    doc.add_paragraph("First section body.")
    doc.add_heading("Details", level=1)
    doc.add_paragraph("Second section body.")
    doc.save(docx_path)
    docx_segments = segment_document(docx_path, "docx")
    assert [seg["section"] for seg in docx_segments] == ["Overview", "Details"]
    assert docx_segments[0]["page"] is None


def _write_two_page_pdf(path: Path) -> None:
    """Minimal two-page PDF with extractable text (no reportlab/fpdf here)."""
    def stream(text: str) -> bytes:
        body = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode()
        return b"<< /Length %d >>\nstream\n%s\nendstream" % (len(body), body)

    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R 5 0 R] /Count 2 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Resources << /Font << /F1 7 0 R >> >> /Contents 4 0 R >>",
        stream("Page one alpha content."),
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Resources << /Font << /F1 7 0 R >> >> /Contents 6 0 R >>",
        stream("Page two beta content."),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, obj in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n".encode() + obj + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    for offset in offsets:
        out += f"{offset:010d} 00000 n \n".encode()
    out += (f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
            f"startxref\n{xref}\n%%EOF\n").encode()
    path.write_bytes(bytes(out))


def test_chunk_with_provenance_tags_section_and_page():
    chunks = chunk_with_provenance(DOC_A, "alpha.txt", page=3)
    assert chunks
    assert all(c["source"] == "alpha.txt" and c["page"] == 3 for c in chunks)
    assert {c["section"] for c in chunks} == {"Alpha Report", "Sales", "Costs"}
    assert [c["chunk_index"] for c in chunks] == list(range(len(chunks)))


# ---------------------------------------------------------------------------
# Engine: React validation, charts, regeneration (SG-0335/0336/0338/0345)
# ---------------------------------------------------------------------------

def test_validate_react_source_accepts_subset_rejects_banned():
    info = validate_react_source(REACT_COUNTER)
    assert info == {"component": "App", "uses_state": True, "has_click": True, "has_map": False}
    assert validate_react_source("function App() { return <div>Hi</div>; }")["uses_state"] is False
    for bad in (
        "import React from 'react';\nfunction App() { return <div/>; }",
        "function App() { fetch('/x'); return <div/>; }",
        "function App() { const [x, setX] = useState(0); useEffect(() => {}, []); return <div/>; }",
        "function App() { document.title = 'x'; return <div/>; }",
        "function NotApp() { return <div/>; }",
        "function App() { return <div/>;",
    ):
        with pytest.raises(DocumentCapabilityError):
            validate_react_source(bad)


def test_chart_validation_and_from_rows():
    chart = chart_from_rows("Sales", [{"label": "A", "value": 10}, {"label": "B", "value": 20}])
    assert chart == {"title": "Sales", "kind": "bar",
                     "rows": [{"label": "A", "value": 10}, {"label": "B", "value": 20}]}
    assert validate_chart_content(json.dumps(chart)) == chart
    for bad in ('{"title": "x", "rows": []}', '{"rows": [{"label": "A", "value": 1}]}',
                '{"title": "x", "kind": "scatter", "rows": [{"label": "A", "value": 1}]}',
                '{"title": "x", "rows": [{"label": "A", "value": "ten"}]}',
                '{"title": "x", "kind": "line", "rows": [{"label": "A", "value": 1}]}',
                'not json'):
        with pytest.raises(DocumentCapabilityError):
            validate_chart_content(bad)


def test_canonical_diagram_reemits_nodes_then_edges():
    source = "B[Process]\nA[Start]\nA --> B\nB -- yes --> C\nC[End]"
    assert canonical_diagram(source) == "B[Process]\nA[Start]\nC[End]\nA --> B\nB -- yes --> C\n"
    with pytest.raises(DocumentCapabilityError):
        canonical_diagram("just some text, no nodes")


def test_regenerate_content_covers_every_artifact_type():
    doc = regenerate_content("doc", "# Title\n\nBody   \n\n\n\nMore")
    assert doc == "# Title\n\nBody\n\nMore\n"
    doc_source = regenerate_content("doc", "old", source_text=DOC_A)
    assert doc_source.startswith("# Regenerated document")
    assert "Alpha Report" in doc_source or "Springfield" in doc_source
    fields_doc = regenerate_content(
        "doc", "old", source_text=DOC_A,
        schema={"fields": [{"name": "revenue", "type": "money"}]})
    assert "$1,250,000" in fields_doc
    assert regenerate_content("diagram", "B[Process]\nA[Start]\nA --> B") == "B[Process]\nA[Start]\nA --> B\n"
    chart = regenerate_content("chart", json.dumps({"title": "T", "kind": "bar",
                                                    "rows": [{"label": "A", "value": 1}]}))
    assert json.loads(chart)["rows"] == [{"label": "A", "value": 1}]
    chart_rows = regenerate_content("chart", json.dumps({"title": "T", "rows": []}),
                                    rows=[{"label": "X", "value": 3}])
    assert json.loads(chart_rows) == {"title": "T", "kind": "bar", "rows": [{"label": "X", "value": 3}]}
    assert regenerate_content("react", "old", source_text=REACT_COUNTER) == REACT_COUNTER
    assert regenerate_content("code", "print(1)   ", source_text="print(2)\n") == "print(2)\n"
    assert regenerate_content("html", "<p>old</p>", source_text="<p>new</p>") == "<p>new</p>"
    assert regenerate_content("design", "# D", source_text="# D2") == "# D2"
    with pytest.raises(DocumentCapabilityError):
        regenerate_content("react", "function App() { fetch('/x'); return <div/>; }")
    with pytest.raises(DocumentCapabilityError):
        regenerate_content("chart", '{"title": "x", "rows": []}')
    with pytest.raises(DocumentCapabilityError):
        regenerate_content("unknown", "x")
    with pytest.raises(DocumentCapabilityError):
        regenerate_content("code", "", source_text="   ")


# ---------------------------------------------------------------------------
# API: document capability endpoints
# ---------------------------------------------------------------------------

def _api_client(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path}/test.db")
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth(client, username):
    creds = {"username": username, "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}", "X-CSRF-Token": data["csrf_token"]}


def _second_auth(client, username):
    import secrets

    from backend.auth import _hash_password
    from backend.database import AsyncSessionLocal
    from backend.models import User
    from fastapi.testclient import TestClient

    creds = {"username": username, "password": "StrongPass123!"}

    async def seed():
        salt = secrets.token_hex(16)
        async with AsyncSessionLocal() as db:
            db.add(User(username=creds["username"], password_salt=salt,
                        password_hash=_hash_password(creds["password"], salt)))
            await db.commit()

    asyncio.run(seed())
    reader = TestClient(client.app)
    login = reader.post("/api/auth/login", json=creds)
    assert login.status_code == 200, login.text
    data = login.json()
    return reader, {"Authorization": f"Bearer {data['access_token']}",
                    "X-CSRF-Token": data["csrf_token"]}


async def _seed_file(owner_id, tmp_path, filename, text):
    """Seed an owned UploadedFile row; returns its id."""
    from backend.database import AsyncSessionLocal
    from backend.models import UploadedFile

    stored = tmp_path / filename
    stored.write_text(text, encoding="utf-8")
    file_id = "abcdef123456"

    async with AsyncSessionLocal() as db:
        db.add(UploadedFile(id=file_id, owner_id=owner_id, filename=filename,
                            stored_path=str(stored), extension=filename.rsplit(".", 1)[-1],
                            size_bytes=len(text), extracted_text=text))
        await db.commit()
    return file_id


def _user_id(username):
    from backend.database import AsyncSessionLocal
    from backend.models import User
    from sqlalchemy import select

    async def lookup():
        async with AsyncSessionLocal() as db:
            return await db.scalar(select(User.id).where(User.username == username))

    return asyncio.run(lookup())


def test_api_summarize_extract_compare_report_synthesize(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client, "doc_user")
    r = client.post("/api/documents/summarize",
                    json={"text": DOC_A, "style": "short", "format": "bullets"}, headers=headers)
    assert r.status_code == 200, r.text
    assert r.json()["sentence_count"] <= 3
    assert r.json()["summary"].startswith("- ")
    assert all(s in DOC_A for s in r.json()["sentences"])
    r = client.post("/api/documents/extract-structured", json={
        "text": DOC_A, "schema": {"fields": [{"name": "revenue", "type": "money"},
                                             {"name": "region", "type": "text"}]}}, headers=headers)
    assert r.status_code == 200, r.text
    assert r.json()["fields"] == {"revenue": "$1,250,000", "region": "North."}
    r = client.post("/api/documents/extract-structured", json={
        "text": DOC_A, "schema": {"fields": [{"name": "x", "type": "weird"}]}}, headers=headers)
    assert r.status_code == 422
    r = client.post("/api/documents/compare",
                    json={"text_a": DOC_A, "text_b": DOC_B, "name_a": "Alpha", "name_b": "Beta"},
                    headers=headers)
    assert r.status_code == 200, r.text
    assert r.json()["common_count"] >= 2
    r = client.post("/api/documents/report", json={
        "title": "Q1 review",
        "documents": [{"name": "Alpha", "text": DOC_A}, {"name": "Beta", "text": DOC_B}]},
        headers=headers)
    assert r.status_code == 200, r.text
    assert r.json()["markdown"].startswith("# Q1 review")
    assert "## Alpha" in r.json()["markdown"]
    r = client.post("/api/documents/synthesize", json={
        "texts": [{"name": "Alpha", "text": DOC_A}, {"name": "Beta", "text": DOC_B}],
        "question": "How many units did Springfield sell and what was the revenue?"},
        headers=headers)
    assert r.status_code == 200, r.text
    assert r.json()["files_covered"] == 2
    assert {c["file"] for c in r.json()["citations"]} == {"Alpha", "Beta"}
    r = client.post("/api/documents/synthesize", json={"texts": [], "question": "What?"}, headers=headers)
    assert r.status_code == 422
    big = "word " * 1_100_000
    r = client.post("/api/documents/summarize", json={"text": big}, headers=headers)
    assert r.status_code == 422
    assert "Preview" in r.json()["detail"] or "too large" in r.json()["detail"]


def test_api_document_endpoints_use_owned_files_and_segments(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client, "doc_owner")
    owner_id = _user_id("doc_owner")
    file_id = asyncio.run(_seed_file(owner_id, tmp_path, "alpha.txt", DOC_A))
    r = client.post("/api/documents/summarize", json={"file_id": file_id, "style": "short"},
                    headers=headers)
    assert r.status_code == 200, r.text
    assert r.json()["source"] == "alpha.txt"
    r = client.get(f"/api/documents/{file_id}/segments", headers=headers)
    assert r.status_code == 200, r.text
    assert [s["section"] for s in r.json()["segments"]] == ["Alpha Report", "Sales", "Costs"]
    assert r.json()["citations"][1] == "alpha.txt · §Sales"
    other, other_headers = _second_auth(client, "doc_snoop")
    assert other.post("/api/documents/summarize", json={"file_id": file_id},
                      headers=other_headers).status_code == 404
    assert other.get(f"/api/documents/{file_id}/segments", headers=other_headers).status_code == 404
    assert client.post("/api/documents/summarize", json={"file_id": "000000000000"},
                       headers=headers).status_code == 404


# ---------------------------------------------------------------------------
# API: artifacts — from-data, regeneration, import-external, run outputs
# ---------------------------------------------------------------------------

def test_api_from_data_creates_chart_artifact(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client, "viz_user")
    r = client.post("/api/artifacts/from-data", json={
        "title": "Sales", "kind": "bar",
        "rows": [{"label": "Springfield", "value": 30750}, {"label": "Shelbyville", "value": 21400}]},
        headers=headers)
    assert r.status_code == 201, r.text
    assert r.json()["type"] == "chart"
    got = client.get(f"/api/artifacts/{r.json()['id']}", headers=headers)
    assert got.status_code == 200, got.text
    chart = json.loads(got.json()["content"])
    assert chart["title"] == "Sales" and len(chart["rows"]) == 2
    assert client.post("/api/artifacts/from-data", json={
        "title": "Bad", "kind": "scatter",
        "rows": [{"label": "A", "value": 1}]}, headers=headers).status_code == 422
    assert client.post("/api/artifacts/from-data", json={
        "title": "Bad", "rows": [{"label": "A", "value": "ten"}]},
        headers=headers).status_code == 422


def test_api_regenerate_covers_every_type_with_version_guard(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client, "regen_user")
    fixtures = [
        ("doc", "# Title\n\nBody   \n\n\n\nMore", {}, "# Title\n\nBody\n\nMore\n"),
        ("diagram", "B[Process]\nA[Start]\nA --> B", {}, "B[Process]\nA[Start]\nA --> B\n"),
        ("chart", json.dumps({"title": "T", "kind": "bar", "rows": [{"label": "A", "value": 1}]}),
         {}, json.dumps({"title": "T", "kind": "bar", "rows": [{"label": "A", "value": 1}]})),
        ("code", "print(1)", {}, "print(1)"),
        ("html", "<p>old</p>", {}, "<p>old</p>"),
        ("design", "# D", {}, "# D"),
        ("react", REACT_COUNTER, {}, REACT_COUNTER),
    ]
    for artifact_type, content, payload, expected in fixtures:
        created = client.post("/api/artifacts", json={
            "title": f"{artifact_type} artifact", "type": artifact_type, "content": content},
            headers=headers)
        assert created.status_code == 201, (artifact_type, created.text)
        artifact_id = created.json()["id"]
        stale = client.post(f"/api/artifacts/{artifact_id}/regenerate",
                            json={"expected_version": 99, **payload}, headers=headers)
        assert stale.status_code == 409, artifact_type
        regenerated = client.post(f"/api/artifacts/{artifact_id}/regenerate",
                                  json={"expected_version": 1, **payload}, headers=headers)
        assert regenerated.status_code == 201, (artifact_type, regenerated.text)
        assert regenerated.json()["version"] == 2
        got = client.get(f"/api/artifacts/{artifact_id}", headers=headers)
        assert got.json()["content"] == expected, artifact_type
    # Regeneration from a new source: doc -> report, chart -> new rows.
    created = client.post("/api/artifacts", json={
        "title": "Doc", "type": "doc", "content": "old"}, headers=headers)
    artifact_id = created.json()["id"]
    regenerated = client.post(f"/api/artifacts/{artifact_id}/regenerate",
                              json={"source_text": DOC_A}, headers=headers)
    assert regenerated.status_code == 201, regenerated.text
    assert "Regenerated document" in client.get(
        f"/api/artifacts/{artifact_id}", headers=headers).json()["content"]
    created = client.post("/api/artifacts", json={
        "title": "Chart", "type": "chart",
        "content": json.dumps({"title": "T", "rows": [{"label": "A", "value": 1}]})},
        headers=headers)
    artifact_id = created.json()["id"]
    regenerated = client.post(f"/api/artifacts/{artifact_id}/regenerate",
                              json={"rows": [{"label": "X", "value": 3}]}, headers=headers)
    assert regenerated.status_code == 201, regenerated.text
    assert json.loads(client.get(
        f"/api/artifacts/{artifact_id}", headers=headers).json()["content"])["rows"] == [
        {"label": "X", "value": 3}]
    # React with a banned construct is rejected; another account gets 404.
    created = client.post("/api/artifacts", json={
        "title": "Bad react", "type": "react",
        "content": "function App() { fetch('/x'); return <div/>; }"}, headers=headers)
    assert created.status_code == 422
    other, other_headers = _second_auth(client, "regen_snoop")
    assert other.post(f"/api/artifacts/{artifact_id}/regenerate", json={},
                      headers=other_headers).status_code == 404
    assert client.post("/api/artifacts", json={
        "title": "Nope", "type": "mermaid", "content": "x"}, headers=headers).status_code == 422


def test_api_import_external_ssrf_guard_and_mocked_import(tmp_path, monkeypatch):
    from backend.api_routes import artifacts_routes

    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client, "import_user")
    # SSRF guard: loopback / private / non-http URLs are refused before any fetch.
    for bad_url in ("http://127.0.0.1:9/evil.png", "http://10.0.0.5/x.png",
                    "http://192.168.1.1/x.png", "ftp://example.com/x.png"):
        r = client.post("/api/artifacts/import-external", json={"url": bad_url}, headers=headers)
        assert r.status_code == 422, (bad_url, r.text)
    monkeypatch.setattr("backend.config.settings.UPLOAD_DIR", tmp_path / "uploads")
    monkeypatch.setattr(
        artifacts_routes, "_fetch_external",
        lambda _url: ("image/png", "chart.png", b"\x89PNG\r\n\x1a\n" + b"\x00" * 64))
    r = client.post("/api/artifacts/import-external",
                    json={"url": "https://example.com/chart.png"}, headers=headers)
    assert r.status_code == 201, r.text
    assert r.json()["filename"] == "chart.png" and r.json()["extension"] == "png"
    file_id = r.json()["file_id"]
    preview = client.get(f"/api/files/{file_id}/preview", headers=headers)
    assert preview.status_code == 200, preview.text
    other, other_headers = _second_auth(client, "import_snoop")
    assert other.get(f"/api/files/{file_id}/preview", headers=other_headers).status_code in (403, 404)


def _poll_run(client, run_id, headers, timeout=15.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        r = client.get(f"/api/data-analysis/runs/{run_id}", headers=headers)
        assert r.status_code == 200, r.text
        body = r.json()
        if body["status"] in ("done", "failed"):
            return body
        time.sleep(0.1)
    raise AssertionError(f"run {run_id} did not finish: {body}")


def test_api_run_artifact_creates_chart_from_completed_run(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client, "run_user")
    dataset = client.post("/api/data-analysis/datasets", json={
        "name": "Sales over time",
        "csv_text": "date,sales\n2026-01-01,100\n2026-01-02,150\n2026-01-03,130\n"},
        headers=headers)
    assert dataset.status_code == 201, dataset.text
    run = client.post("/api/data-analysis/runs", json={
        "dataset_id": dataset.json()["id"], "ops": []}, headers=headers)
    assert run.status_code == 202, run.text
    run_id = run.json()["id"]
    finished = _poll_run(client, run_id, headers)
    assert finished["status"] == "done", finished
    assert finished["result"]["chart"]["chart"]["kind"] == "line"
    artifact = client.post(f"/api/data-analysis/runs/{run_id}/artifact", headers=headers)
    assert artifact.status_code == 201, artifact.text
    assert artifact.json()["type"] == "chart"
    got = client.get(f"/api/artifacts/{artifact.json()['id']}", headers=headers)
    chart = json.loads(got.json()["content"])
    assert chart["kind"] == "line" and len(chart["rows"]) == 3
    other, other_headers = _second_auth(client, "run_snoop")
    assert other.post(f"/api/data-analysis/runs/{run_id}/artifact",
                      headers=other_headers).status_code == 404


# ---------------------------------------------------------------------------
# SG-0325: follow-up file reuse is provider-independent (async client)
# ---------------------------------------------------------------------------

def _sse_frames(text):
    frames = []
    event = None
    data_lines = []
    for line in text.splitlines():
        if line.startswith("event:"):
            event = line.split(":", 1)[1].strip()
        elif line.startswith("data:"):
            data_lines.append(line.split(":", 1)[1].lstrip())
        elif line == "":
            if event or data_lines:
                frames.append((event, "\n".join(data_lines)))
            event, data_lines = None, []
    if event or data_lines:
        frames.append((event, "\n".join(data_lines)))
    return frames


@pytest.mark.asyncio
async def test_follow_up_reuses_attached_file_across_providers(tmp_path, monkeypatch):

    from backend import llm
    from backend.config import settings
    from backend.database import AsyncSessionLocal, Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from backend.models import Message, UploadedFile, User
    from backend.providers.base import ModelInfo
    from backend.response_events import ModelCapabilities, ResponseEventBuilder
    from httpx import ASGITransport, AsyncClient
    from sqlalchemy import select

    settings.DATABASE_URL = f"sqlite+aiosqlite:///{tmp_path}/test.db"
    reset_engine_for_testing()
    engine = get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    app = create_app()
    marker = "ZEBRA-FACT-98765"
    file_text = f"The secret ingredient is {marker}. Springfield sold 30750 units."

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        registered = await client.post("/api/auth/register",
                                       json={"username": "followup", "password": "StrongPass123!"})
        assert registered.status_code == 201, registered.text
        csrf = client.cookies.get("sangam_csrf")
        if csrf:
            client.headers["X-CSRF-Token"] = csrf
        owner_id = await db_scalar(select(User.id).where(User.username == "followup"))
        file_id = "abcdef987654"
        stored = tmp_path / "note.txt"
        stored.write_text(file_text, encoding="utf-8")
        async with AsyncSessionLocal() as db:
            db.add(UploadedFile(id=file_id, owner_id=owner_id, filename="note.txt",
                                stored_path=str(stored), extension="txt",
                                size_bytes=len(file_text), extracted_text=file_text))
            await db.commit()

        first_model = ModelInfo("openrouter::fixture/model", "Fixture", "openrouter", "Fixture",
                                context_window=4096,
                                capabilities=ModelCapabilities(temperature_adjustable=True))
        second_model = ModelInfo("ollama::other-model", "Other", "ollama", "Ollama",
                                 context_window=4096,
                                 capabilities=ModelCapabilities(temperature_adjustable=True))

        def model_for(model_id):
            return first_model if model_id.startswith("openrouter::") else second_model

        monkeypatch.setattr("backend.api_routes.chat_stream_routes.get_catalog_model", model_for)
        seen_contents = []

        async def stream_fixture(**request):
            seen_contents.append(request["messages"][-1]["content"])
            builder = ResponseEventBuilder("openrouter", request["model_id"], request["message_id"])
            yield builder.message_start()
            for event in builder.text_delta("Fixture reply"):
                yield event
            yield builder.text_end()
            yield builder.message_end()

        monkeypatch.setattr(llm, "stream_response_events", stream_fixture)
        first = await client.post("/api/chat/stream", json={
            "model": "openrouter::fixture/model",
            "messages": [{"role": "user", "content": "What is the secret ingredient?"}],
            "file_ids": [file_id]})
        assert first.status_code == 200, first.text
        assert marker in seen_contents[-1]  # explicit attachment reaches the model
        chat_id = next(data for event, data in _sse_frames(first.text) if event == "chat_id")
        # The first user message was persisted with its file_ids.
        saved = await db_scalar(select(Message.file_ids).where(
            Message.chat_id == chat_id, Message.role == "user"))
        assert saved == file_id
        # Follow-up under a DIFFERENT provider, no new attachment: the old
        # provider-prefix gate would drop the file; D-DOC-3 reuses it.
        second = await client.post("/api/chat/stream", json={
            "model": "ollama::other-model", "chat_id": chat_id,
            "messages": [{"role": "user", "content": "What is the secret ingredient?"},
                         {"role": "assistant", "content": "Fixture reply"},
                         {"role": "user", "content": "And how many units did Springfield sell?"}]})
        assert second.status_code == 200, second.text
        assert marker in seen_contents[-1], seen_contents[-1][:500]
    await engine.dispose()


async def db_scalar(stmt):
    from backend.database import AsyncSessionLocal

    async with AsyncSessionLocal() as db:
        return await db.scalar(stmt)
