"""P3-75 (#37 awesome-llm-apps A1-A15): corrective/typed-refusal RAG,
diagnosis, panel regroup, release brief, hash chain, skill proposals,
scope creep, commit history, dependency check, stalled audit, reader
pass, measured token savers, dashboard artifact."""
import subprocess

import pytest
from backend import rag
from backend.review_tools import (
    anonymize_reviews,
    chain_append,
    chain_verify,
    commit_history,
    compact_tabular,
    compact_tool_output,
    dashboard_spec,
    dependency_check,
    rag_diagnosis,
    reader_pass,
    regroup_panel,
    release_brief,
    render_dashboard_html,
    scope_creep,
    skill_proposal,
    stalled_audit,
    token_report,
    upgrade_verdict,
)

# A1/A2 corrective + typed refusal -------------------------------------

def test_corrective_retries_and_refuses_weak(monkeypatch):
    calls = []

    def fake_hybrid(query, file_ids, top_k=5):
        calls.append(query)
        if "capital" in query and len(calls) > 1:
            return [{"text": "The capital of France is Paris.",
                     "filename": "geo.txt", "file_id": "f1", "score": 0.9}]
        return [{"text": "unrelated cooking notes", "filename": "x.txt",
                 "file_id": "f2", "score": 0.2}]

    monkeypatch.setattr(rag, "retrieve_hybrid_chunks", fake_hybrid)
    out = rag.retrieve_corrective_chunks(
        "what is the capital of France", ["f1"])
    assert out["retried"] is True and out["answered"] is True
    assert out["grade"] == "strong"

    monkeypatch.setattr(rag, "retrieve_hybrid_chunks",
                        lambda _q, _f, **_kw: [
                            {"text": "cooking", "filename": "x",
                             "file_id": "f2", "score": 0.1}])
    out = rag.retrieve_corrective_chunks("quantum zebra widgets", ["f2"])
    assert out["answered"] is False and out["grade"] == "weak"


def test_exact_quote_citation_gate():
    chunks = [{"text": "Revenue was 42 million in 2025.", "file_id": "f1"}]
    ok = rag.validate_citations(
        [{"quote": "Revenue was 42 million", "file_id": "f1"}], chunks)
    assert ok["valid"] is True and ok["answered"] is True
    bad = rag.validate_citations([{"quote": "Revenue was 99 million"}], chunks)
    assert bad["answered"] is False
    assert rag.validate_citations([], chunks)["answered"] is False


# A3 diagnosis ----------------------------------------------------------

def test_rag_diagnosis_stages():
    assert rag_diagnosis(query="q", chunks=[])["stage"] == "retrieval"
    chunks = [{"text": "teal widgets revenue grew", "score": 0.9,
               "filename": "a.txt"}]
    gen = rag_diagnosis(query="teal widgets revenue", chunks=chunks,
                        answer="Revenue grew to 777 units.")
    assert gen["stage"] == "generation"
    absent = rag_diagnosis(query="teal widgets", chunks=chunks,
                           expected_source="missing.txt")
    assert absent["stage"] == "retrieval"


# A4 panel --------------------------------------------------------------

def test_panel_regroup_contested_and_unreadable():
    reviews = anonymize_reviews(
        [{"author": "m1", "text": "1. bug"}, {"author": "m2", "text": "1. bug"}],
        seed=3)
    labels = [r["label"] for r in reviews]
    rebuttals = [
        {"author": "m1", "text": f"UPHOLD: {labels[1]}1 -- real bug"},
        {"author": "m2", "text": f"REJECT: {labels[1]}1 -- not a bug"},
        {"author": "m3", "text": "no readable positions here"},
    ]
    out = regroup_panel(reviews, rebuttals)
    assert out["contested"] == [f"{labels[1]}1"]
    assert out["unreadable_rebuttals"] == ["m3"]


# A5/A10 release + dependency ------------------------------------------

def test_release_brief_filters_noise():
    out = release_brief([
        {"dependency": "a", "current": "1.0.0", "latest": "1.0.1",
         "notes": "bug fixes"},
        {"dependency": "b", "current": "1.0.0", "latest": "2.0.0",
         "notes": "breaking: removed old API; security fix CVE-1"},
    ])
    assert out["filtered"] == 1
    assert out["attention"][0]["dependency"] == "b"
    assert "security" in out["attention"][0]["signals"]


def test_dependency_check_and_upgrade():
    out = dependency_check(
        "pathlib==1.0.1\nrequests\nrequests==2.0\nrequests==3.0\nflask>=3\n")
    kinds = {f["kind"] for f in out["findings"]}
    assert {"stdlib-pin", "unpinned", "conflicting-pins"} <= kinds
    assert upgrade_verdict("x", "1.0", "2.0", "breaking changes")["verdict"] == "risky"
    assert upgrade_verdict("x", "1.0.0", "1.0.1", "fixes")["verdict"] == "safe"


def test_dependency_brief_automation_validates():
    from backend.automations import validate_automation
    assert validate_automation("daily", "dependency-brief") is None


# A6 hash chain ----------------------------------------------------------

def test_hash_chain_tamper_evident():
    chain = []
    for action in ("verify", "run", "report"):
        chain.append(chain_append(chain, actor="agent-1", action=action,
                                  at="2026-12-11"))
    assert chain_verify(chain)["valid"] is True
    chain[1]["detail"] = "altered"
    verdict = chain_verify(chain)
    assert verdict["valid"] is False and verdict["broken_at"] == 1


# A7 skill proposal ------------------------------------------------------

def test_skill_proposal_only_improves_when_better():
    criteria = [{"name": "mentions tests", "must_contain": "run tests"},
                {"name": "no secrets", "must_not_contain": "api_key"}]
    out = skill_proposal("Do the thing.", "Do the thing, then run tests.",
                         criteria)
    assert out["improves"] is True and "Proposal only" in out["note"]
    worse = skill_proposal("run tests", "skip everything", criteria)
    assert worse["improves"] is False


# A8 scope creep ---------------------------------------------------------

def test_scope_creep_keep_split_justify():
    diff = """diff --git a/src/parser.py b/src/parser.py
+++ b/src/parser.py
+    if node is None: return
diff --git a/.github/workflows/ci.yml b/.github/workflows/ci.yml
+++ b/.github/workflows/ci.yml
+  - run: echo hi
diff --git a/src/unrelated.py b/src/unrelated.py
+++ b/src/unrelated.py
+print('x')
"""
    out = scope_creep(diff, "fix null dereference in parser")
    by_path = {f["path"]: f for f in out["files"]}
    assert by_path["src/parser.py"]["verdict"] == "keep"
    assert by_path[".github/workflows/ci.yml"]["verdict"] == "justify"
    assert by_path["src/unrelated.py"]["verdict"] == "split"


# A9 commit history ------------------------------------------------------

def test_commit_history(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    def git(*args):
        subprocess.run(["git", "-C", str(repo), *args], check=True,
                       capture_output=True,
                       env={"PATH": "/usr/bin:/bin", "HOME": str(tmp_path),
                            "GIT_AUTHOR_NAME": "T", "GIT_AUTHOR_EMAIL": "t@t",
                            "GIT_COMMITTER_NAME": "T",
                            "GIT_COMMITTER_EMAIL": "t@t"})
    git("init", "-q")
    (repo / "cache.py").write_text("x = 1\n", encoding="utf-8")
    (repo / "helper.py").write_text("y = 2\n", encoding="utf-8")
    git("add", ".")
    git("commit", "-qm", "add cache workaround for #12")
    (repo / "cache.py").write_text("x = 2\n", encoding="utf-8")
    (repo / "helper.py").write_text("y = 3\n", encoding="utf-8")
    git("add", ".")
    git("commit", "-qm", "tune cache")
    out = commit_history(str(repo), "cache.py")
    assert out["introducing"]["subject"].startswith("add cache")
    assert "workaround" in out["introducing"]["signals"]
    assert out["co_changes"] and out["co_changes"][0]["path"] == "helper.py"
    with pytest.raises(ValueError):
        commit_history(str(tmp_path), "cache.py")


# A11 stalled ------------------------------------------------------------

def test_stalled_audit_recommends_one():
    out = stalled_audit([
        {"name": "almost", "last_activity_days_ago": 90, "commits": 30,
         "has_readme": True, "has_deploy_config": False,
         "recent_subjects": ["add stripe billing"]},
        {"name": "active", "last_activity_days_ago": 2, "commits": 5},
    ])
    assert [p["name"] for p in out["stalled"]] == ["almost"]
    assert "payments-auth-wall" in out["stalled"][0]["causes"]
    assert out["recommendation"]["project"] == "almost"
    assert len(out["recommendation"]["steps"]) <= 7


# A12 reader pass --------------------------------------------------------

def test_reader_pass_report_only():
    text = "# Launch notes\n\nShort hook? Yes.\n\n" + ("word " * 220)
    out = reader_pass(text, "backend engineers")
    assert out["skim"]["title"] == "Launch notes"
    assert out["attention"][2]["flags"]
    assert "never rewrites" in out["note"] or "not real readers" in out["note"]


# A13/A14 measured savers ------------------------------------------------

def test_compact_tabular_measured_and_refuses_irregular():
    rows = [{"id": i, "name": f"svc-{i}", "status": "ok", "ms": 100 + i}
            for i in range(100)]
    report = token_report(rows)
    assert report["saving_pct"] > 40  # measured ~57% on this fixture shape
    assert compact_tabular("r", [{"a": {"nested": 1}}]) is None
    assert compact_tabular("r", [{"a": 1}, {"b": 2}]) is None


def test_compact_tool_output_keeps_needle():
    items = [{"level": "INFO", "msg": "ok", "ms": 50} for _ in range(200)]
    items[137] = {"level": "FATAL", "msg": "PG-5523 exhausted", "ms": 9999}
    out = compact_tool_output(items)
    assert out["omitted"] > 150
    assert any("PG-5523" in str(i) for i in out["kept"])


# A15 dashboard ----------------------------------------------------------

def test_dashboard_spec_and_html():
    spec = dashboard_spec("Ops", [
        {"kind": "kpi", "title": "Uptime", "value": "99.9%", "label": "30d"},
        {"kind": "chart", "title": "Latency",
         "rows": [{"label": "p50", "value": 12}, {"label": "p95", "value": 40}]},
    ])
    html_body = render_dashboard_html(spec)
    assert "Ops" in html_body and "99.9%" in html_body and "p95" in html_body
    assert "<script" not in html_body
    with pytest.raises(ValueError):
        dashboard_spec("", [])


# Routes -----------------------------------------------------------------

def _api_client(tmp_path, monkeypatch):
    import asyncio
    import os
    import sys
    from pathlib import Path
    os.environ["TEST_MODE"] = "1"
    root = Path(__file__).resolve().parents[1]
    if str(root / "mainfiles") not in sys.path:
        sys.path.insert(0, str(root / "mainfiles"))
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient
    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/test.db")
    monkeypatch.setenv("CHROMA_DB_PATH", str(tmp_path / "chromadb"))
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app(), raise_server_exceptions=False)


@pytest.fixture
def client(tmp_path, monkeypatch):
    return _api_client(tmp_path, monkeypatch)


def _auth(client):
    creds = {"username": "p375_user", "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post(
        "/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def test_review_routes_and_dashboard_artifact(client):
    with client:
        h = _auth(client)
        r = client.post("/api/review/scope-creep", headers=h, json={
            "intent": "fix parser",
            "diff": "+++ b/src/parser.py\n+fix\n+++ b/other.py\n+x\n"})
        assert r.status_code == 200, r.text
        assert r.json()["summary"]["keep"] == 1
        r = client.post("/api/review/dependency-check", headers=h,
                        json={"manifest": "requests\n"})
        assert r.json()["findings"][0]["kind"] == "unpinned"
        r = client.post("/api/writing/first-reader", headers=h,
                        json={"text": "# Title\n\nHook? Yes.\n\nBody."})
        assert r.status_code == 200 and r.json()["skim"]["title"] == "Title"
        # Skill apply without approval refuses — never silent overwrite.
        r = client.post("/api/review/skill-proposal/apply", headers=h,
                        json={"skill": "x", "proposed": "y"})
        assert r.status_code == 422
        # Dashboard assembles into the existing artifact system.
        r = client.post("/api/review/dashboard", headers=h, json={
            "title": "Ops",
            "panels": [{"kind": "kpi", "title": "Uptime",
                        "value": "99.9%", "label": "30d"}]})
        assert r.status_code == 201, r.text
        assert r.json()["artifact_id"]
        r = client.get(f"/api/artifacts/{r.json()['artifact_id']}",
                       headers=h)
        assert r.status_code == 200, r.text
