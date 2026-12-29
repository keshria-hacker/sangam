"""Round Q lane D (research/documents/design/media sweep).

Defects reproduced in real Chromium (desktop + 390px, isolated
backend, mock provider, no media engines) at base bad181e9e:

1. Past-research list and status line showed raw codes
   ("(planned)", "Research status · planned"); plain words now.
   Source-notes and per-question summaries also left [S#]
   citations unlinked while the report linked them.
2. Media gallery search promised "Prompt, kind, or status" and
   cards show plain kinds, but searching "Text to speech" or
   "Generate image" matched nothing and hid every card.
3. PowerPoint/OpenDocument slide exports silently dropped code
   blocks and any second heading on a slide (verified in the
   downloaded .pptx at both widths; Word/text kept them).
4. Multi-step media gallery showed raw status codes, hid the
   failure reason (no-engine honesty lost), and had no Cancel
   or Delete+Undo, unlike the one-job gallery.

Verified working, no change: research plan review/reject and
failed-search plain note, document create/edit/save and the
other export formats, design brief/guide persistence + CSS
download after reload, colour-vision set + reload, media
delete+Undo, no phone overflow.
"""
from __future__ import annotations

import asyncio
import io
import os
import sys
import zipfile
from pathlib import Path

os.environ["TEST_MODE"] = "1"

from cryptography.fernet import Fernet  # noqa: E402

os.environ.setdefault("MASTER_KEY", Fernet.generate_key().decode())

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(ROOT / "mainfiles"))

FE = ROOT / "mainfiles" / "frontend" / "js"


def _read(rel: str) -> str:
    return (FE / rel).read_text(encoding="utf-8")


def _client(tmp_path, monkeypatch):
    async def _create_all():
        import backend.models  # noqa: F401 — register tables
        from backend.config import settings
        from backend.database import (
            Base,
            get_engine,
            reset_engine_for_testing,
        )

        monkeypatch.setattr(
            settings, "DATABASE_URL",
            f"sqlite+aiosqlite:///{tmp_path}/rq-d-test.db")
        reset_engine_for_testing()
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    from backend.main import create_app
    from fastapi.testclient import TestClient

    client = TestClient(create_app())
    r = client.post("/api/auth/register", json={
        "username": "rq_d_user", "password": "StrongPass123!"})
    data = r.json()
    headers = {"Authorization": f"Bearer {data['access_token']}",
               "X-CSRF-Token": data["csrf_token"]}
    return client, headers


def test_research_status_plain_and_citations_linked():
    research = _read("features/knowledge/research.js")
    assert "Not started yet" in research
    assert "Did not finish" in research
    assert "Research status · ${job.status}" not in research
    assert "(${job.status})" not in research
    assert "statusLabel(job.status)" in research
    # Source notes + per-question summary link real citations
    # through the same safe-source path as the report.
    assert "summary.append(citedText(section.summary))" in research
    assert "li.append(citationNode(item.source_id)" in research


def test_media_history_search_matches_plain_kind_and_status(
        tmp_path, monkeypatch):
    client, h = _client(tmp_path, monkeypatch)
    for payload in ({"kind": "tts", "text": "Namaste duniya"},
                    {"kind": "image", "prompt": "a red kite"}):
        r = client.post("/api/media-jobs", headers=h, json=payload)
        assert r.status_code == 202, r.text
    # No engines in the test env: both jobs fail plainly.
    jobs = client.get("/api/media-jobs", headers=h).json()["jobs"]
    assert {j["status"] for j in jobs} == {"failed"}
    for query, kind in (("Text to speech", "tts"),
                        ("Generate image", "image"),
                        ("Failed", None)):
        data = client.get("/api/media-history", headers=h,
                          params={"q": query}).json()
        assert data["count"] >= 1, (query, data)
        if kind:
            assert [i["kind"] for i in data["items"]] == [kind]


def test_slide_exports_keep_code_and_second_heading():
    from backend.document_export import export_document

    content = ("# Heading One\n\nEdited words here.\n\n"
               "```python\nprint('hi-code')\n```\n\n"
               "## Second Heading\n\nMore words.\n")
    for fmt in ("pptx", "odp"):
        result = export_document("RQD Doc", content, "doc", fmt)
        with zipfile.ZipFile(io.BytesIO(result.data)) as z:
            text = " ".join(
                z.read(name).decode("utf-8", "ignore")
                for name in z.namelist() if name.endswith(".xml"))
        assert "hi-code" in text, fmt
        assert "Second Heading" in text, fmt
        assert "Edited words" in text, fmt


def test_studio_gallery_plain_status_error_cancel_delete_undo():
    studio = _read("features/media/studio.js")
    assert "statusLabel(j.status)" in studio
    assert "escapeHtml(j.status)" not in studio
    # Failure reason (incl. no-engine honesty) on the card.
    assert "j.status === 'failed' && j.error" in studio
    # Cancel while live, Delete+Undo when finished, like media.js.
    assert "data-cancel-job" in studio
    assert "data-delete-job" in studio
    assert "undo_journal_id" in studio
    assert "showConfirmDialog" in studio
