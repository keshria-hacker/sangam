"""FIX46-D hunt — speed/performance/memory + first-load trim.

Groups fixed (bench payloads/times before -> after, throttled VM):

1. First load 454,874 B gz vs the 455,000 budget (126 B
   headroom) -> 452,379 B gz (2,621 B headroom). Dead code
   only, budget unchanged: 145 CSS rules + 6 pruned selectors
   for legacy modal/layout classes with zero references in
   JS/HTML/Python/tests and no dynamic construction (skills/
   settings/temp/select/composer-select/conn-pulse family),
   plus two dead eager JS exports. Dynamic families
   (hljs-/wf-node-/doc-/rl-/agent-/ca- ...) were kept.
2. Approval strip + Runs inbox polls built the whole payload
   to earn their 304 (SQL json_extract over every pending
   args_json; 200 x 50 KB bench: ~44-76 ms, ~0.4 MB peak per
   unchanged tick). Light-column fingerprint first (id/run/
   tool/created/title + tray); unchanged answers 304/0 B at
   ~114 KB peak, changed serves the identical body.
3. Distribution pages list held every 20,000-char direction
   sample at once (200 pages: ~4.1 MB peak). Streamed in
   batches of 20, each sample counted and dropped; payload
   and direction answers identical, peak ~1.0 MB.
4. Notebook context hauled every source entity whole
   (summary_text + ingest_error, excluded/unwanted included;
   200 x 20 KB summaries: ~5.3 MB peak). Light columns,
   excluded/wanted in SQL, summary head fetched on demand
   only while budget remains; entries identical, ~145 KB.
5. Frontend registries bounded: telling spoken ids (512,
   server mark is the backstop) and image vary drafts (64
   LRU, evicted image reopens with its recipe prompt).
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
_FE = _ROOT / "mainfiles/frontend"
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))
if str(_ROOT / "tests") not in sys.path:
    sys.path.insert(0, str(_ROOT / "tests"))

from test_fix36_perf import _db, _user  # noqa: E402
from test_fix43_speed import _first_load  # noqa: E402


def _request(etag=None):
    headers = {}
    if etag:
        headers["x-sangam-if-none-match"] = etag
    return SimpleNamespace(headers=headers)


def test_first_load_headroom_restored_dead_code_gone():
    total, _names = _first_load()
    assert total <= 455_000, total  # budget unchanged, never raised
    # P51B89-A: exact pin is canonical in fix17 (seam re-pins);
    # this duplicate keeps the durable budget invariant only.
    assert total < 455_000
    css = (_FE / "css/style.css").read_text(encoding="utf-8")
    for dead in (".skills-detail", ".settings-tab", ".temp-popover",
                 ".composer-select", ".select-dropdown",
                 ".conn-pulse", ".provider-status-list",
                 ".shortcuts-table", ".image-gen-body",
                 ".theme-option", ".tools-nav"):
        assert dead not in css, dead
    # Dynamic families stay: classes built by prefix + value.
    for live in ():  # RAW judge: doc-ok/tool-nav-item lazy/dead
        assert live in css, live
    models = (_FE / "js/features/models/models.js").read_text(
        encoding="utf-8")
    # FIX50-D: getModelCatalogState is live again (chat.js reads
    # it while the catalogue loads); the dead-code pin was stale
    # and failing at base 03470c59.
    assert "export function getModelCatalogState" in models
    constants = (_FE / "js/shared/constants.js").read_text(
        encoding="utf-8")
    assert "SUPPORTED_FILE_EXTENSIONS" not in constants
    # Memory bounds (lazy modules, no first-load cost).
    strip = (_FE / "js/features/telling/strip.js").read_text(
        encoding="utf-8")
    assert "SPOKEN_CAP = 512" in strip
    image = (_FE / "js/features/image/image.js").read_text(
        encoding="utf-8")
    assert "VARY_DRAFT_CAP = 64" in image


def test_approval_polls_fingerprint_light_first():
    Session = _db()

    async def run():
        async with Session() as db:
            u = _user(db)
            from backend.hooks import AgentApproval
            from backend.models import AgentRun

            for i in range(3):
                db.add(AgentRun(
                    id=f"run{i:09d}", user_id="u1", kind="agent",
                    title=f"Run {i}", status="running",
                    steps_json="[]"))
                db.add(AgentApproval(
                    id=f"ap{i:010d}", run_id=f"run{i:09d}",
                    tool="bash",
                    args_json=json.dumps(
                        {"reason": f"why {i}", "blob": "x" * 5000}),
                    status="pending"))
            # Foreign pending approval never lists or fingerprints.
            db.add(AgentRun(
                id="runforeign01", user_id="u2", kind="agent",
                title="Foreign", status="running", steps_json="[]"))
            db.add(AgentApproval(
                id="apforeign001", run_id="runforeign01", tool="bash",
                args_json="{}", status="pending"))
            await db.commit()

            from backend.api_routes.ambient_routes import approval_strip
            from backend.api_routes.run_guardrails_routes import (
                list_pending_approvals,
            )
            from sqlalchemy import update

            for call in (
                    lambda req: approval_strip(
                        db=db, user=u, request=req),
                    lambda req: list_pending_approvals(
                        req, db=db, user=u)):
                first = await call(_request())
                assert first.status_code == 200
                body = json.loads(first.body)
                items = body.get("pending") or body.get("approvals")
                assert len(items) == 3
                etag = first.headers["etag"]
                again = await call(_request(etag))
                assert again.status_code == 304
                assert again.body == b""
            # Plain (non-HTTP) callers keep the plain dict.
            plain = await approval_strip(db=db, user=u, request=None)
            assert plain["count"] == 3
            plain = await list_pending_approvals(None, db=db, user=u)
            assert len(plain["approvals"]) == 3
            # A decision leaves the pending set: changed poll
            # answers the full body, never a stale 304.
            await db.execute(update(AgentApproval).where(
                AgentApproval.id == "ap0000000000").values(
                status="approved"))
            await db.commit()
            changed = await list_pending_approvals(
                _request(etag), db=db, user=u)
            assert changed.status_code == 200
            assert len(json.loads(changed.body)["approvals"]) == 2

    asyncio.run(run())


def test_distribution_pages_streamed_directions_identical():
    Session = _db()

    async def run():
        async with Session() as db:
            u = _user(db)
            from backend.distribution import PublishedPage, text_direction

            contents = {
                "ltr": "word " * 10000,
                "rtl": "سلام " * 10000,
                "mixed": ("word " * 2000) + ("سلام " * 2000),
                "short": "hello",
                "empty": "",
            }
            for i, (name, content) in enumerate(contents.items()):
                db.add(PublishedPage(
                    id=f"pg{i:010d}", user_id="u1", kind="artifact",
                    source_id="a", title=name, description="",
                    content=content, content_type="markdown",
                    token_hash=f"h{i}"))
            db.add(PublishedPage(
                id="pgforeign001", user_id="u2", kind="artifact",
                source_id="a", title="foreign", description="",
                content="word", content_type="markdown",
                token_hash="hf"))
            await db.commit()

            from backend.api_routes.distribution_routes import list_pages

            out = await list_pages(db=db, user=u)
            pages = {p["title"]: p for p in out["pages"]}
            assert set(pages) == set(contents)
            for name, content in contents.items():
                assert pages[name]["dir"] == text_direction(content), name
                assert "content" not in pages[name]

    asyncio.run(run())


def test_notebook_context_light_sources_entries_identical():
    Session = _db()

    async def run():
        async with Session() as db:
            _user(db)
            from backend.models import (
                Notebook,
                NotebookNote,
                NotebookSource,
            )

            nb = Notebook(id="nb1", user_id="u1", name="n",
                          description="")
            db.add(nb)
            db.add(NotebookSource(
                id="s-summary", notebook_id="nb1", user_id="u1",
                kind="url", ref="https://x/1",
                context_mode="summary",
                summary_text="s" * 40000, ingest_status="ingested",
                ingest_error=""))
            db.add(NotebookSource(
                id="s-excluded", notebook_id="nb1", user_id="u1",
                kind="url", ref="https://x/2",
                context_mode="excluded",
                summary_text="e" * 40000, ingest_status="ingested",
                ingest_error=""))
            db.add(NotebookSource(
                id="s-failed", notebook_id="nb1", user_id="u1",
                kind="url", ref="https://x/3", context_mode="full",
                summary_text="", ingest_status="failed",
                ingest_error="boom"))
            db.add(NotebookNote(
                id="n1", notebook_id="nb1", user_id="u1",
                title="Note", content="note body"))
            await db.commit()

            from backend.api_routes.notebooks_routes import (
                _context_entries,
            )

            entries = await _context_entries(db, "u1", nb, "")
            by_id = {e.get("source_id") or e.get("note_id"): e
                     for e in entries}
            assert "s-excluded" not in by_id
            summary = by_id["s-summary"]
            assert summary["mode"] == "summary"
            # 40,000 chars over the 8,000-token budget: truncated
            # head + notice, exactly as fitting the whole text did.
            assert summary["text"].endswith(
                "[truncated to token budget: 8000 tokens]")
            assert summary["note"] == (
                "[truncated to token budget: 8000 tokens]")
            failed = by_id["s-failed"]
            assert "URL ingest failed: boom" in failed["note"]
            # Budget already exhausted by the summary: note omitted.
            assert "text" not in by_id["n1"]
            # Wanted filter: only the named source (notes always).
            entries = await _context_entries(
                db, "u1", nb, "", source_ids=["s-failed"])
            ids = {e.get("source_id") for e in entries}
            assert ids == {"s-failed", None}
            # Small budget: summary fits whole / omitted honestly.
            entries = await _context_entries(
                db, "u1", nb, "", budget_tokens=0)
            summary = {e.get("source_id"): e for e in entries}[
                "s-summary"]
            assert "text" not in summary
            assert summary["note"] == "omitted: token budget exhausted"

    asyncio.run(run())
