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

Lane Z2 re-pin (2026-12-23, base 085ad2cf5): SB-08 later
killed path-token share links on purpose (token rides in
the fragment, POSTed to the shell), so the shared-link
checks below assert that true contract instead of the old
path form; the canonical freeze slimmed the front-door
docs, so the docs check pins batch-113/112 seam history
where it now lives (HANDOVER + ALL_GIVEN_LINKS) and pins
the front doors to current truth linking CURRENT_STATE,
instead of requiring copied batch history everywhere.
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
    # SB-08: the token rides in the fragment and is POSTed to
    # the shell; old path-token links are dead on purpose.
    # The shell itself carries the plain dead-link sentence,
    # a bad POSTed token gets the plain shared-link sentence,
    # and the old path form is a plain not-found sentence —
    # none of them echo the typed token.
    shell = client.get("/api/notes/shared")
    assert shell.status_code == 200, shell.text
    assert "This link no longer works." in shell.text
    assert "SECRETXYZ" not in shell.text
    bad = client.post("/api/notes/shared", content="SECRETXYZ")
    assert bad.status_code == 404, bad.text
    _plain(bad.text)
    assert "SECRETXYZ" not in bad.text
    shared = client.get("/api/notes/shared/SECRETXYZ")
    assert shared.status_code == 404
    _plain(shared.json()["detail"])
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
    # Lane Z2 re-pin: the canonical freeze slimmed the
    # front-door docs and CURRENT_STATE now says every other
    # document links there instead of copying batch history.
    # Batch-113/112 seam history is pinned where it lives
    # (HANDOVER + ALL_GIVEN_LINKS); the front doors are
    # pinned to current truth and must not copy the seam
    # hashes back in as if they were current state.
    def read(rel):
        return (_ROOT / rel).read_text(encoding="utf-8")
    for rel in ("README.md", "docs/README.md",
                "docs/planning/HANDOVER.md"):
        text = read(rel)
        assert "729" in text and "4 Partial" in text, rel
        assert "CURRENT_STATE" in text, rel
    # ARCHITECTURE.md no longer copies the count: it points at
    # CURRENT_STATE.md (which wins) and states its own limits.
    arch_text = read("ARCHITECTURE.md")
    assert "CURRENT_STATE.md wins" in arch_text
    assert "not claimed perfect" in arch_text
    for rel in ("docs/planning/HANDOVER.md",
                "docs/planning/ALL_GIVEN_LINKS.md"):
        text = read(rel)
        assert "batch 113 seam was `31bcd7742`" in text, rel
        assert "batch 112 seam was `d0802e031`" in text, rel
    readme = read("README.md")
    assert "Version 1.0.0" in readme
    assert "729 Implemented / 4 Partially" in readme
    assert "`development` branch" in readme
    assert "not perfect, and never claimed perfect" in readme
    assert "125 given entries" in readme
    assert "31bcd7742" not in readme
    assert "d0802e031" not in readme
    index = read("docs/README.md")
    assert "Version 1.0.0" in index
    assert "729 Implemented / 4 Partially implemented /" in index
    assert "0 Not implemented, of 733" in index
    assert "not perfect, and never claimed perfect" in index
    assert "that file wins" in index
    assert "125 given" in index
    assert "31bcd7742" not in index
    assert "d0802e031" not in index
    arch = read("ARCHITECTURE.md")
    assert "current-state document" in arch
    assert "not a history" in arch
    assert "`development` branch" in arch
    assert "CURRENT_STATE.md wins" in arch
    assert "Not perfect, not gate-passed" in arch
    assert "31bcd7742" not in arch
    assert "d0802e031" not in arch
    state = read("docs/planning/CURRENT_STATE.md")
    assert "729 Implemented / 4 Partially / 0 Not" in state
    # Gate R4 re-pin: the first-load figure moves with the
    # frontend (454,508 -> 454,502 at merge lane 26), so pin
    # the CURRENT_STATE line's own consistency instead of a
    # stale exact figure: used + headroom == 455,000 budget,
    # used within budget. The exact byte pin lives in the
    # first-load tests (e.g. test_fix17_speed).
    pin = re.search(
        r"First-load pin ([\d,]+) / 455,000 B gz — "
        r"([\d,]+) B gz used,\s+([\d,]+) B headroom", state)
    assert pin, "CURRENT_STATE first-load pin line missing"
    pin_used = int(pin.group(1).replace(",", ""))
    assert pin_used == int(pin.group(2).replace(",", ""))
    assert pin_used + int(pin.group(3).replace(",", "")) == 455_000
    assert pin_used <= 455_000
    assert "1,623 tracked" in state
    assert "Lane Z2" in state and "085ad2cf5" in state
    assert "test_p51b114_f" in state
    links = read("docs/planning/ALL_GIVEN_LINKS.md")
    nums = [int(n) for n in re.findall(r"^\|\s*(\d+)\s*\|",
                                       links, re.M)]
    assert nums == list(range(1, 126))
    assert "Grand total given: 125" in links
    assert "116 numbered links" in links
    assert "#117–#122 name-only" in links
    assert "batches 19–126" in links
    rows = json.loads(read(
        "docs/planning/FEATURE_TRACEABILITY.json"))
    assert Counter(r["observed_status"] for r in rows) == {
        "Implemented": 729, "Partially implemented": 4}
