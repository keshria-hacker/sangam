"""Round T lane B — research-job delete Undo + fresh journeys.

Priority residual reproduced at base 6464caee6: deleting a
research job was permanent ("This cannot be undone") while
calendar/life/habit/email-draft/media deletes all journal an
Undo. The report, sources, learnings, citations, reviewed plan
and cost ledger went with no way back.

Fix contract:
- Delete journals the whole job + ledger in the same
  transaction and returns ``undo_journal_id`` (None, honestly,
  when the snapshot is over the journal cap).
- Undo restores the same id whole. It never runs the research
  again: a finished job comes back finished, a planned job
  comes back planned (plan review kept), and a job deleted
  mid-run comes back stopped/failed in plain words — never
  "running" with nothing running, never auto-spending.
- A notebook deleted since drops the link, said plainly,
  instead of resurrecting a dangling pointer.
- Owner-scoped, exactly once (the journal's standing rules).
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(ROOT / "mainfiles"))

FE = ROOT / "mainfiles" / "frontend" / "js"


def _client(tmp_path, monkeypatch):
    import backend.models  # noqa: F401
    import backend.research.deep_research  # noqa: F401
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/rtb.db")
    reset_engine_for_testing()

    async def _create():
        async with get_engine().begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create())
    return TestClient(create_app())


def _auth(client, username="rtb_user"):
    creds = {"username": username, "password": "StrongPass123!"}
    resp = client.post("/api/auth/register", json=creds)
    data = resp.json() if resp.status_code == 201 else \
        client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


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
            db.add(User(username=username, password_salt=salt,
                        password_hash=_hash_password(creds["password"], salt)))
            await db.commit()

    asyncio.run(seed())
    reader = TestClient(client.app)
    login = reader.post("/api/auth/login", json=creds)
    assert login.status_code == 200, login.text
    data = login.json()
    return reader, {"Authorization": f"Bearer {data['access_token']}",
                    "X-CSRF-Token": data["csrf_token"]}


def _make_job(client, h, question="How do solar panels work?"):
    r = client.post("/api/research/jobs", headers=h,
                    json={"question": question})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _seed_finished(job_id, **overrides):
    """Turn a planned job into a finished one with a ledger,
    the way a real run + report leaves it (no provider call)."""
    from backend.database import AsyncSessionLocal
    from backend.research.deep_research import ResearchJob, ResearchRunLedger

    async def seed():
        async with AsyncSessionLocal() as db:
            job = await db.get(ResearchJob, job_id)
            job.status = overrides.get("status", "done")
            job.queries_json = json.dumps(["solar panels winter"])
            job.sources_json = json.dumps([{
                "source_id": "S1", "title": "Solar guide",
                "url": "https://example.com/solar",
                "snippet": "Panels still work in winter."}])
            job.learnings_json = json.dumps([{
                "source_id": "S1",
                "text": "Panels still work in winter [S1]."}])
            job.report_md = overrides.get(
                "report_md", "# Answer\nPanels work in winter [S1].")
            job.citations_json = json.dumps(["S1"])
            job.evidence_json = json.dumps([{"level": 1, "sufficient": True}])
            job.error = overrides.get("error")
            if "notebook_id" in overrides:
                job.notebook_id = overrides["notebook_id"]
            db.add(ResearchRunLedger(
                job_id=job.id, user_id=job.user_id, mode="standard",
                planner="template",
                sub_questions_json=json.dumps(["winter output"]),
                sections_json=json.dumps([{
                    "question": "winter output",
                    "summary": "Lower but real [S1].",
                    "source_ids": ["S1"]}]),
                cost_json=json.dumps({
                    "total_tokens": 120, "prompt_tokens": 100,
                    "completion_tokens": 20, "cost_usd": None,
                    "model": "local", "note": "Counted locally."}),
                claims_json=json.dumps([{
                    "band": "high", "score": 0.9,
                    "text": "Panels work in winter.",
                    "reason": "One agreeing source."}]),
                resume_json=json.dumps(
                    {"frontier": [], "visited": ["https://example.com/solar"]})))
            await db.commit()

    asyncio.run(seed())


def test_delete_finished_research_undo_restores_whole(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    job_id = _make_job(client, h)
    _seed_finished(job_id)
    before = client.get(f"/api/research/jobs/{job_id}", headers=h).json()

    deleted = client.delete(f"/api/research/jobs/{job_id}", headers=h)
    assert deleted.status_code == 200, deleted.text
    undo_id = deleted.json().get("undo_journal_id")
    assert undo_id, deleted.text
    assert client.get(f"/api/research/jobs/{job_id}",
                      headers=h).status_code == 404

    undone = client.post(f"/api/undo/{undo_id}", headers=h, json={})
    assert undone.status_code == 200, undone.text
    message = undone.json()["message"]
    # Restoring must say plainly it does not run/spend again.
    assert "will not run" in message

    after = client.get(f"/api/research/jobs/{job_id}", headers=h)
    assert after.status_code == 200, after.text
    after = after.json()
    for field in ("id", "question", "status", "report", "sources",
                  "learnings", "citations", "queries", "evidence",
                  "breadth", "depth", "word_budget", "depth_mode",
                  "domains", "plan", "plan_status", "sections", "cost",
                  "claim_confidence", "created_at"):
        assert after[field] == before[field], field
    assert after["status"] == "done"
    # Exactly once: a second Undo is refused, job stays whole.
    again = client.post(f"/api/undo/{undo_id}", headers=h, json={})
    assert again.status_code == 409, again.text
    assert client.get(f"/api/research/jobs/{job_id}",
                      headers=h).status_code == 200


def test_delete_planned_research_undo_keeps_reviewed_plan_no_run(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    job_id = _make_job(client, h, "Best monsoon travel in Kerala?")
    decided = client.post(
        f"/api/research/jobs/{job_id}/plan/decide", headers=h, json={
            "decision": "approve",
            "annotations": [{"step_id": "step-1",
                             "text": "Kerala monsoon safe routes",
                             "comment": "June only", "skipped": False}]})
    assert decided.status_code == 200, decided.text
    before = decided.json()
    assert before["plan_status"] != "unreviewed"

    deleted = client.delete(f"/api/research/jobs/{job_id}", headers=h).json()
    undone = client.post(f"/api/undo/{deleted['undo_journal_id']}",
                         headers=h, json={})
    assert undone.status_code == 200, undone.text
    after = client.get(f"/api/research/jobs/{job_id}", headers=h).json()
    # Back as planned with the reviewed plan — not run, not reset.
    assert after["status"] == "planned"
    assert after["plan_status"] == before["plan_status"]
    assert after["plan"] == before["plan"]
    assert after["report"] is None


def test_delete_mid_run_research_undo_comes_back_stopped(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    job_id = _make_job(client, h, "Interrupted question?")
    _seed_finished(job_id, status="running", report_md=None)

    deleted = client.delete(f"/api/research/jobs/{job_id}", headers=h).json()
    undone = client.post(f"/api/undo/{deleted['undo_journal_id']}",
                         headers=h, json={})
    assert undone.status_code == 200, undone.text
    after = client.get(f"/api/research/jobs/{job_id}", headers=h).json()
    # Never "running" with nothing running, never auto-resumed.
    assert after["status"] == "failed"
    assert "deleted" in (after["error"] or "")
    assert "stopped" in undone.json()["message"]


def test_research_undo_owner_scoped_and_notebook_link_dropped(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    other_client, other = _second_auth(client, "rtb_other")
    job_id = _make_job(client, h, "Notebook research?")
    # Notebook that no longer exists (deleted since the run).
    _seed_finished(job_id, notebook_id="nb-gone000000")

    deleted = client.delete(f"/api/research/jobs/{job_id}", headers=h).json()
    undo_id = deleted["undo_journal_id"]
    # Another account cannot undo (or see) it.
    assert other_client.post(f"/api/undo/{undo_id}", headers=other,
                             json={}).status_code == 404
    assert other_client.get(f"/api/research/jobs/{job_id}",
                            headers=other).status_code == 404

    undone = client.post(f"/api/undo/{undo_id}", headers=h, json={})
    assert undone.status_code == 200, undone.text
    after = client.get(f"/api/research/jobs/{job_id}", headers=h).json()
    assert after["notebook_id"] is None
    assert "notebook" in undone.json()["message"].lower()


def test_oversize_research_delete_says_no_undo_honestly(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    job_id = _make_job(client, h, "Huge report?")
    _seed_finished(job_id, report_md="word " * 500_000)  # > journal cap

    deleted = client.delete(f"/api/research/jobs/{job_id}", headers=h)
    assert deleted.status_code == 200, deleted.text
    # No broken Undo offered; the delete itself still works.
    assert deleted.json().get("undo_journal_id") is None
    assert client.get(f"/api/research/jobs/{job_id}",
                      headers=h).status_code == 404


def test_nested_quote_exports_as_nested_not_raw_marker():
    """Fresh documents journey: the preview renders ``> >`` as a
    quote inside a quote; exports leaked the second ``>`` as
    literal text (HTML ``&gt; Nested``, Word/ODT ``> Nested``)
    and flattened the nesting."""
    import io
    import zipfile

    from backend.document_export import export_document

    doc = "> Outer words\n> > Inner words\n> > > Deepest words\n"
    html = export_document("T", doc, "document", "html").data.decode()
    assert "&gt; Inner" not in html and "&gt; Deepest" not in html
    assert "<blockquote><p>Outer words</p></blockquote>" in html
    assert ("<blockquote><blockquote><p>Inner words</p>"
            "</blockquote></blockquote>") in html
    txt = export_document("T", doc, "document", "txt").data.decode()
    assert "> Outer words" in txt
    assert "> > Inner words" in txt
    assert "> > > Deepest words" in txt
    for fmt in ("docx", "odt"):
        data = export_document("T", doc, "document", fmt).data
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            text = " ".join(
                zf.read(name).decode("utf-8", "ignore")
                for name in zf.namelist() if name.endswith(".xml"))
        assert "Inner words" in text and "Deepest words" in text, fmt
        assert "&gt; Inner" not in text and "> Inner" not in text, fmt


def test_research_screen_offers_undo_in_plain_words():
    research = (FE / "features" / "knowledge" / "research.js") \
        .read_text(encoding="utf-8")
    # The confirm no longer claims permanent deletion, and the
    # delete toast carries the journal Undo (email-draft pattern),
    # with honest words when no Undo copy could be kept.
    assert "This cannot be undone" not in research
    assert "undo_journal_id" in research
    assert "Undo brings it back" in research
    assert "too large to keep an undo copy" in research
    assert "/undo/" in research
