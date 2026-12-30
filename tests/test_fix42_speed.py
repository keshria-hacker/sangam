"""FIX42-E hunt — speed/performance/memory + customer E2E.

5 defect groups fixed (bench payloads before -> after):

1. Prompt library list hauled/shipped every body whole
   (100 KB cap, unbounded count) and parsed variables per row
   for cards showing body[:160] (100 prompts: 5.52 MB -> 36 KB).
   Preview + body_truncated; variables omitted; Use/Copy/Edit
   load the whole prompt from detail; search debounced (every
   keystroke refetched the whole list).
2. Email draft list shipped body+cc+attachments whole for rows
   showing subject/to/status/source (50: 1.02 MB -> 13 KB).
   Omitted, not emptied; new owner-scoped detail route; Edit
   loads the whole draft (never edits/saves a light row).
3. Transcript list shipped uncapped verbatim text whole for a
   screen slicing text[:300] (50: 1.01 MB -> 21 KB). SQL
   preview + text_truncated; detail route whole; storage
   stays uncapped.
4. Observation list hauled/parsed/shipped evidence +
   refinement_history whole for kind/claim/proof/strength
   rows (50: 1.04 MB -> 14 KB). Omitted with evidence_count
   counted in SQL; detail whole.
5. Workflow run history shipped every step input/output whole
   (100 runs x 2 steps: 4.08 MB -> 243 KB) for a view showing
   20 runs slicing each to 400 chars, and latestRunId hauled
   100 runs for one id. Light steps carry 401-char previews;
   history asks limit=20, latest limit=1; detail whole.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from tests.route_request import empty_request

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))
if str(_ROOT / "tests") not in sys.path:
    sys.path.insert(0, str(_ROOT / "tests"))

import backend.memory.observation_models  # noqa: E402,F401
import backend.memory.transcript_models  # noqa: E402,F401
from test_fix36_perf import _db, _user  # noqa: E402


def _seed(db):
    from backend.email_inbox import EmailDraft
    from backend.memory.observation_models import Observation
    from backend.memory.transcript_models import MemoryTranscript
    from backend.models import SavedPrompt, Workflow, WorkflowRun

    for i in range(100):
        db.add(SavedPrompt(
            id=f"p{i}", user_id="u1", title=f"t{i}",
            body="x {{name}} " * 5000, category="g", tags='["a"]'))
    db.add(SavedPrompt(id="psmall", user_id="u1", title="small",
                       body="hi {{who}}", category="g", tags="[]"))
    for i in range(50):
        db.add(EmailDraft(
            id=f"d{i}", user_id="u1", subject=f"s{i}",
            body="b" * 20000, to_json='["a@b.c"]', cc_json='["c@d.e"]',
            attachments_json='[{"filename":"f.txt"}]'))
    for i in range(50):
        db.add(MemoryTranscript(
            id=f"tr{i}", user_id="u1", chat_id="c1", role="user",
            text="t" * 20000))
    ev = json.dumps([{"quote": "q" * 500}] * 20)
    for i in range(50):
        db.add(Observation(
            id=f"o{i}", user_id="u1", kind="fact", claim=f"c{i}",
            claim_norm=f"c{i}", evidence_json=ev,
            refinement_history_json=ev, proof_count=20,
            strength=0.9, status="open"))
    db.add(Observation(
        id="obad", user_id="u1", kind="fact", claim="bad",
        claim_norm="bad", evidence_json="{corrupt",
        refinement_history_json='{"not":"array"}', proof_count=0,
        strength=0.1, status="open"))
    db.add(Workflow(
        id="w1", user_id="u1", name="wf",
        definition_json=json.dumps(
            {"nodes": [{"id": "n1", "type": "x"},
                       {"id": "n2", "type": "y"}]})))
    nr = json.dumps({
        f"n{k}": {"status": "succeeded",
                  "input": {"v": "i" * 10000},
                  "output": {"v": "o" * 10000}, "attempts": 1}
        for k in (1, 2)})
    for i in range(100):
        db.add(WorkflowRun(
            id=f"r{i}", workflow_id="w1", user_id="u1",
            status="succeeded", input_json="{}", output_json="{}",
            node_results_json=nr))


def test_light_lists_and_detail_whole():
    Session = _db()

    async def run():
        async with Session() as db:
            u = _user(db)
            _seed(db)
            await db.commit()
            other = SimpleNamespace(id="u2", username="u2")

            from backend.api_routes.email_routes import get_email_draft, list_email_drafts
            from backend.api_routes.memory_research_routes import (
                get_observation,
                list_observation_rows,
            )
            from backend.api_routes.memory_v2_routes import get_transcript_row, list_transcript_rows
            from backend.api_routes.prompts_routes import get_prompt, list_prompts
            from backend.api_routes.workflows_routes import get_run, list_runs
            from fastapi import HTTPException

            out = await list_prompts(q=None, category=None, db=db,
                                     current_user=u)
            assert len(json.dumps(out).encode()) < 100_000
            big = [p for p in out["prompts"] if p["id"] == "p0"][0]
            assert len(big["body"]) == 161 and big["body_truncated"]
            assert "variables" not in big
            small = [p for p in out["prompts"]
                     if p["id"] == "psmall"][0]
            assert small["body"] == "hi {{who}}"
            assert not small["body_truncated"]
            whole = await get_prompt("p0", db=db, current_user=u)
            assert len(whole["body"]) == 55_000
            assert whole["variables"][0]["name"] == "name"

            out = await list_email_drafts(request=empty_request(), db=db, user=u)
            assert len(json.dumps(out).encode()) < 100_000
            assert out["total"] == 50
            row = out["drafts"][0]
            # G3/RO-C: cc and attachment names (small) ride the
            # light row so the send confirmation names every
            # recipient and file; body and attachment contents
            # stay out.
            assert "body" not in row
            assert row["cc"] == ["c@d.e"]
            assert row["attachment_names"] == ["f.txt"]
            assert "attachments" not in row
            assert row["subject"] and row["to"] == ["a@b.c"]
            whole = await get_email_draft(row["id"], request=empty_request(), db=db, user=u)
            assert len(whole["body"]) == 20_000
            assert whole["cc"] == ["c@d.e"]
            assert whole["attachments"][0]["filename"] == "f.txt"
            with pytest.raises(HTTPException) as exc:
                await get_email_draft(row["id"], request=empty_request(), db=db, user=other)
            assert exc.value.status_code == 404

            out = await list_transcript_rows(db=db, user=u)
            assert len(json.dumps(out).encode()) < 100_000
            row = out["transcripts"][0]
            assert len(row["text"]) == 301 and row["text_truncated"]
            whole = await get_transcript_row(row["id"], db=db, user=u)
            assert len(whole["text"]) == 20_000
            with pytest.raises(HTTPException) as exc:
                await get_transcript_row(row["id"], db=db, user=other)
            assert exc.value.status_code == 404

            out = await list_observation_rows(db=db, user=u)
            assert len(json.dumps(out).encode()) < 100_000
            row = [o for o in out["observations"]
                   if o["id"] == "o0"][0]
            assert "evidence" not in row
            assert "refinement_history" not in row
            assert row["evidence_count"] == 20
            assert row["claim"] == "c0" and row["proof_count"] == 20
            bad = [o for o in out["observations"]
                   if o["id"] == "obad"]
            if bad:  # strength order may page it out of the 50
                assert bad[0]["evidence_count"] == 0
            whole = await get_observation("o0", db=db, user=u)
            assert len(whole["evidence"]) == 20
            assert len(whole["refinement_history"]) == 20

            out = await list_runs("w1", db=db, user=u)
            assert len(json.dumps(out).encode()) < 400_000
            step = out["runs"][0]["steps"][0]
            assert "input" not in step and "output" not in step
            assert len(step["input_preview"]) == 401
            assert len(step["output_preview"]) == 401
            assert step["status"] == "succeeded"
            whole = await get_run("w1", out["runs"][0]["id"],
                                  db=db, user=u)
            assert len(whole["steps"][0]["input"]["v"]) == 10_000
            assert len(whole["steps"][0]["output"]["v"]) == 10_000

    asyncio.run(run())


def test_frontend_light_list_consumers():
    lib = (_ROOT / "mainfiles/frontend/js/features/library"
           / "library.js").read_text(encoding="utf-8")
    # Whole prompt loaded before use/copy/edit; search debounced.
    assert lib.count("`/prompts/${encodeURIComponent(prompt.id)}`") >= 3
    assert "promptSearchTimer" in lib
    email = (_ROOT / "mainfiles/frontend/js/features/email"
             / "email.js").read_text(encoding="utf-8")
    assert "`/email/drafts/${encodeURIComponent(btn.dataset.draftEdit)}`" \
        in email
    wf = (_ROOT / "mainfiles/frontend/js/features/workflows"
          / "workflows.js").read_text(encoding="utf-8")
    assert "/runs?limit=20" in wf and "/runs?limit=1" in wf
    assert "input_preview" in wf and "output_preview" in wf
