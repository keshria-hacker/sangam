"""P51B114-F features/notes+documents plain states + docs.

Probed first at base 31bcd7742: quick-note pages said
"offset must not be negative" / "Search text is too long
(200 max)", imports said "That file is not a quick-notes
export" (no sentence), notebook save said
"expected_updated_at must be an ISO timestamp", the
all-notes list said "Offset must be at least 0" / "Q is
too long", a web-page source said "URL sources need an
http(s) URL as ref", a missing notebook note said "Note
not found in this notebook", documents said "Provide a
file_id or inline text" and echoed the typed value
("Unknown summary style: 'SECRETXYZ' ...", field
name/type/label echoes, section-heading echoes), and the
note agent tools said bare "Note not found". Docs
re-based to batches 1-113 / 31bcd7742. Tabs/journeys
live results are in P51B114-F.md.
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

_JARGON = ("offset", "SECRETXYZ", "file_id", "inline text",
           "expected_updated_at", "ISO", "as ref", "Unknown",
           "Schema", "schema", "quick-notes export",
           "200 max", "must not be negative", "Q is too",
           "Offset must", "Days must", "synthesis",
           "Synthesis", "segments to", "Preview:")


def _plain(message):
    assert message and message.endswith("."), message
    for word in _JARGON:
        assert word not in message, (word, message)
    return message


def test_note_document_engines_and_tools_plain_no_echo():
    from backend.document_capability import (
        DocumentCapabilityError,
        build_report,
        extract_structured,
        summarize,
        synthesize_across_files,
        validate_schema,
    )
    from backend.note_graph import extract_section, rename_note_propagate

    text = ("Cats sleep all day. Dogs bark at night. "
            "Birds fly south in winter. Fish swim in ponds.")
    for call in (
            lambda: summarize(text, style="SECRETXYZ"),
            lambda: summarize(text, format="SECRETXYZ"),
            lambda: summarize("   "),
            lambda: validate_schema({}),
            lambda: validate_schema({"fields": []}),
            lambda: validate_schema(
                {"fields": [{"name": "SECRETXYZ",
                             "type": "SECRETXYZ"}]}),
            lambda: validate_schema(
                {"fields": [{"name": "a"}, {"name": "a"}]}),
            lambda: validate_schema(
                {"fields": [{"name": "a",
                             "label": "SECRETXYZ" * 20}]}),
            lambda: extract_structured("   ", {"fields": [
                {"name": "a"}]}),
            lambda: build_report("R", [{"name": "SECRETXYZ",
                                        "text": " "}]),
            lambda: build_report("R", []),
            lambda: synthesize_across_files(
                [{"name": "D", "text": text}], "  "),
            lambda: synthesize_across_files([], "what?"),
    ):
        try:
            call()
        except DocumentCapabilityError as exc:
            _plain(str(exc))
        else:  # pragma: no cover - a bad shape was accepted
            raise AssertionError(call)
    # Plain words still work, valid shapes unchanged.
    assert summarize(text, style="brief",
                     format="bullet points")["summary"]
    assert summarize(text)["summary"]
    assert extract_structured(
        "Name: Ana", {"fields": [{"name": "Name"}]})
    # Note graph refusals plain, no heading/id echo.
    _plain(extract_section("# A\n\nbody\n", "SECRETXYZ",
                           "New")["error"])
    _plain(extract_section("# A\n\nx\n\n# A\n\ny\n", "A",
                           "New")["error"])
    _plain(rename_note_propagate([], "SECRETXYZ", "New")["error"])
    assert extract_section("# A\n\nbody\n", "A", "New")["new_note_title"]

    # Agent-tool refusals plain (before any database work
    # for create; missing-note tools need an owner only).
    from backend.auth import tool_owner_id
    from backend.tools.feature_tools import create_note_handler

    token = tool_owner_id.set("p51b114f-owner")
    try:
        async def refusals():
            return [await create_note_handler(title=" ", body=" ")]

        for out in asyncio.run(refusals()):
            _plain(out["error"])
    finally:
        tool_owner_id.reset(token)


def test_notes_documents_api_plain_states(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/p51b114f.db")
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path / "up"))
    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path)
    reset_engine_for_testing()
    app = create_app()

    async def _create():
        async with get_engine().begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create())
    client = TestClient(app, raise_server_exceptions=False)
    creds = {"username": "p51b114f_user",
             "password": "StrongPass123!"}
    data = client.post("/api/auth/register", json=creds).json()
    headers = {"Authorization": f"Bearer {data['access_token']}",
               "X-CSRF-Token": data["csrf_token"]}

    def refused(response, status=422):
        assert response.status_code == status, response.text
        _plain(response.json()["detail"])

    # Quick notes: valid save unchanged, refusals plain.
    made = client.post("/api/quick-notes", headers=headers,
                       json={"title": "Shopping", "body": "milk"})
    assert made.status_code == 201, made.text
    qid = made.json()["id"]
    refused(client.post("/api/quick-notes", headers=headers,
                        json={"title": " ", "body": " "}))
    refused(client.get("/api/quick-notes?offset=-1",
                       headers=headers))
    refused(client.get("/api/quick-notes?q=" + "x" * 201,
                       headers=headers))
    refused(client.patch("/api/quick-notes/nopeSECRETXYZ",
                         headers=headers, json={"title": "x"}), 404)
    refused(client.post("/api/quick-notes/import", headers=headers,
                        content=b"not json SECRETXYZ"))
    refused(client.post("/api/quick-notes/import", headers=headers,
                        json={"format": "SECRETXYZ", "notes": []}))
    refused(client.post(
        "/api/quick-notes/import", headers=headers,
        json={"format": "sangam-quick-notes", "notes": [{}] * 501}))
    refused(client.post(f"/api/quick-notes/{qid}/share",
                        headers=headers, json={"days": 0}))
    refused(client.post(f"/api/quick-notes/{qid}/share",
                        headers=headers, json={"days": 999}))
    shared = client.get("/api/notes/shared/SECRETXYZ")
    assert shared.status_code == 404
    assert "This link no longer works." in shared.text
    assert "SECRETXYZ" not in shared.text

    # Notebooks and their notes.
    nb = client.post("/api/notebooks", headers=headers,
                     json={"name": "Ideas"})
    assert nb.status_code == 201, nb.text
    nbid = nb.json()["id"]
    refused(client.get("/api/notebooks/nopeSECRETXYZ",
                       headers=headers), 404)
    refused(client.put(f"/api/notebooks/{nbid}", headers=headers,
                       json={"name": "Ideas2",
                             "expected_updated_at": "SECRETXYZ"}))
    note = client.post(f"/api/notebooks/{nbid}/notes",
                       headers=headers,
                       json={"title": "First",
                             "content": "# Part\n\nhello\n"})
    assert note.status_code == 201, note.text
    nid = note.json()["id"]
    refused(client.get(f"/api/notebooks/{nbid}/notes/nopeSECRETXYZ",
                       headers=headers), 404)
    refused(client.get("/api/notes?offset=-1", headers=headers))
    refused(client.get("/api/notes?q=" + "x" * 201,
                       headers=headers))
    refused(client.get("/api/notes?limit=0", headers=headers))
    refused(client.post(f"/api/notebooks/{nbid}/sources",
                        headers=headers,
                        json={"kind": "SECRETXYZ", "ref": "x"}))
    refused(client.post(f"/api/notebooks/{nbid}/sources",
                        headers=headers,
                        json={"kind": "url", "ref": "SECRETXYZ"}))
    refused(client.post(f"/api/notebooks/{nbid}/sources",
                        headers=headers,
                        json={"kind": "note",
                              "ref": "nopeSECRETXYZ"}), 404)
    refused(client.post(
        f"/api/notebooks/{nbid}/notes/{nid}/extract-section",
        headers=headers,
        json={"header_title": "SECRETXYZ", "new_title": "New",
              "preview": True}))
    # Plain words still work: a note source in plain words.
    added = client.post(f"/api/notebooks/{nbid}/sources",
                        headers=headers,
                        json={"kind": "note", "ref": nid,
                              "context_mode": "everything"})
    assert added.status_code == 201, added.text

    # Documents: valid summary unchanged, refusals plain.
    doc_text = ("Cats sleep all day. Dogs bark at night. "
                "Birds fly south in winter. Fish swim in ponds.")
    ok = client.post("/api/documents/summarize", headers=headers,
                     json={"text": doc_text, "style": "brief",
                           "format": "bullet points"})
    assert ok.status_code == 200, ok.text
    refused(client.post("/api/documents/summarize",
                        headers=headers, json={}))
    refused(client.post("/api/documents/summarize",
                        headers=headers,
                        json={"file_id": "nopeSECRETXYZ"}), 404)
    refused(client.post("/api/documents/summarize",
                        headers=headers,
                        json={"text": doc_text,
                              "style": "SECRETXYZ"}))
    refused(client.post("/api/documents/extract-structured",
                        headers=headers,
                        json={"text": "Name: Ana", "schema": {}}))
    refused(client.post(
        "/api/documents/extract-structured", headers=headers,
        json={"text": "Name: Ana",
              "schema": {"fields": [{"name": "SECRETXYZ",
                                     "type": "SECRETXYZ"}]}}))
    refused(client.post("/api/documents/report", headers=headers,
                        json={"title": "R", "documents": []}))
    refused(client.post("/api/documents/synthesize",
                        headers=headers, json={"question": "what?"}))
    refused(client.get("/api/documents/nopeSECRETXYZ/segments",
                       headers=headers), 404)

    # Note agent tools: missing note plain, no echo.
    from backend.auth import tool_owner_id
    from backend.tools.feature_tools import (
        delete_note_handler,
        update_note_handler,
    )

    token = tool_owner_id.set("p51b114f-owner")
    try:
        async def tool_refusals():
            return [
                await update_note_handler(
                    note_id="nopeSECRETXYZ", title="x"),
                await delete_note_handler(
                    note_id="nopeSECRETXYZ"),
            ]

        for out in asyncio.run(tool_refusals()):
            _plain(out["error"])
    finally:
        tool_owner_id.reset(token)

    # Memory notes.
    refused(client.get("/api/memory/notes/SECRETXYZ.md",
                       headers=headers), 404)
    refused(client.post("/api/memory/notes", headers=headers,
                        json={"type": "note", "body": "hi"}))


def test_docs_current_to_batch113():
    def read(rel):
        return (_ROOT / rel).read_text(encoding="utf-8")
    for rel in ("README.md", "docs/README.md",
                "docs/planning/HANDOVER.md", "ARCHITECTURE.md"):
        text = read(rel)
        assert "31bcd7742" in text, rel
        assert "d0802e031" in text, rel  # batch-112 seam, history
        assert "729" in text and "4 Partial" in text, rel
    assert "batches 1–113 merged" in read("README.md")
    assert "1,540" in read("README.md")
    assert "3,938 commits" in read("ARCHITECTURE.md")
    assert "450,245" in read("ARCHITECTURE.md")
    assert "1,533 B headroom" in read("ARCHITECTURE.md")
    index = read("docs/README.md")
    assert "1,057 tracked" in index and "1,051 tracked" in index
    assert "| `docs/planning/` | 1,011 |" in index
    assert "940 → 946" in index
    assert "934 → 940" in index
    links = read("docs/planning/ALL_GIVEN_LINKS.md")
    nums = [int(n) for n in re.findall(r"^\|\s*(\d+)\s*\|",
                                       links, re.M)]
    assert nums == list(range(1, 123))
    assert "count stays 122" in links
    assert "31bcd7742" in links
    assert "batches 19–125" in links
    rows = json.loads(read(
        "docs/planning/FEATURE_TRACEABILITY.json"))
    assert Counter(r["observed_status"] for r in rows) == {
        "Implemented": 729, "Partially implemented": 4}
