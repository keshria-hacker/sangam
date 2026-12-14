"""P8-RESEARCH-1: research C14 + defensive security C16 + learning C23.

Non-vacuity: focus actually shapes queries, double-check separates
supported/contradicted/unsupported, SARIF is structurally 2.1.0,
scope deny wins and bad syntax is rejected, progress completion is
sticky and owner-scoped through the real routes.
"""
from __future__ import annotations

import importlib
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

import pytest  # noqa: E402
from backend.research.focus import (  # noqa: E402
    adaptive_stop,
    clarifying_questions,
    double_check,
    focus_rank_bonus,
    normalize_focus,
    rank_suggestions,
    shape_query,
)
from backend.security_export import (  # noqa: E402
    evidence_report,
    owasp_coverage,
    parse_scope_yaml,
    scope_allows,
    to_github_annotations,
    to_sarif,
)

FINDING = {"rule": "injection-sql", "severity": "high", "file": "app.py",
           "line": 12, "evidence": "cursor.execute(f'SELECT {name}')",
           "recommendation": "Use parameter placeholders."}
SECRET = {"rule": "secret-api-key", "severity": "high", "file": "cfg.py",
          "line": 3, "evidence": "api_key = '...'", "recommendation": "Rotate."}


# ------------------------------------------------------------------- C14

def test_focus_shapes_queries_and_rejects_unknown():
    assert shape_query("batteries", "web") == "batteries"
    assert "study paper" in shape_query("batteries", "academic")
    assert "forum" in shape_query("batteries", "discussions")
    with pytest.raises(ValueError):
        normalize_focus("social")
    assert focus_rank_bonus("https://arxiv.org/abs/1", "academic") > 0
    assert focus_rank_bonus("https://example.com/x", "academic") == 0


def test_clarifying_questions_only_when_ambiguous():
    vague = clarifying_questions("best one?")
    assert not vague["ready"] and 1 <= len(vague["questions"]) <= 3
    clear = clarifying_questions(
        "What did the 2024 battery study find about charging speed in winter?")
    assert clear["ready"] and clear["questions"] == []


def test_double_check_three_verdicts_with_spans():
    text = ("The battery charges in 30 minutes in winter conditions. "
            "The battery charges in 90 minutes in winter conditions. "
            "Penguins migrate across the southern ocean every single year.")
    sources = [{"source_id": "s1", "url": "https://example.com/a",
                "text": "The battery charges in 30 minutes in winter "
                        "conditions according to the lab test."}]
    out = double_check(text, sources)
    verdicts = [c["verdict"] for c in out["claims"]]
    assert verdicts == ["supported", "contradicted", "unsupported"], out
    for claim in out["claims"]:
        assert text[claim["start"]:claim["end"]] == claim["text"]
    assert out["counts"] == {"supported": 1, "contradicted": 1,
                             "unsupported": 1}


def test_adaptive_stop_formula_both_ways():
    thin = adaptive_stop([{"text": "one note"}],
                         [{"url": "https://a.example/x"}], ["q one"])
    assert not thin["enough"] and thin["score"] < 0.75
    rich = adaptive_stop(
        [{"text": f"battery charging winter note {i}"} for i in range(8)],
        [{"url": f"https://d{i}.example/x"} for i in range(5)],
        ["battery charging winter"])
    assert rich["enough"] and rich["distinct_domains"] == 5


def test_suggestions_prefix_first_deduped():
    out = rank_suggestions("bat", ["Battery life", "battery life",
                                   "Charging batteries", "Solar"])
    assert out[0] == "Battery life" and len(out) == 2


# ------------------------------------------------------------------- C16

def test_sarif_structure_and_fingerprints():
    sarif = to_sarif([FINDING, SECRET, FINDING])
    assert sarif["version"] == "2.1.0"
    run = sarif["runs"][0]
    assert {r["id"] for r in run["tool"]["driver"]["rules"]} == {
        "injection-sql", "secret-api-key"}
    assert len(run["results"]) == 3
    first = run["results"][0]
    assert first["level"] == "error"
    loc = first["locations"][0]["physicalLocation"]
    assert loc["artifactLocation"]["uri"] == "app.py"
    assert loc["region"]["startLine"] == 12
    assert first["partialFingerprints"]["sangam/v1"] == \
        run["results"][2]["partialFingerprints"]["sangam/v1"]


def test_github_annotations_escaped():
    out = to_github_annotations([{**FINDING, "file": "a,b.py",
                                  "recommendation": "Fix: 100%\nnow"}])
    assert out.startswith("::error file=a%2Cb.py,line=12,")
    assert "100%25%0Anow" in out


def test_owasp_coverage_honest_no_finding():
    cov = owasp_coverage([FINDING, SECRET])
    by_id = {c["id"]: c for c in cov["categories"]}
    assert len(cov["categories"]) == 10
    assert by_id["A03:2021"]["findings"] == 1
    assert by_id["A02:2021"]["findings"] == 1
    assert by_id["A04:2021"]["status"] == "no-finding-not-proof"
    assert by_id["A04:2021"]["checklist_only"] is True


def test_scope_yaml_deny_wins_and_rejects_junk():
    scope = parse_scope_yaml(
        "# own app\nallow:\n  - example.com\n  - '*.example.com'\n"
        "deny:\n  - admin.example.com\n")
    assert scope_allows("https://example.com/", scope)["allowed"]
    assert scope_allows("https://app.example.com/", scope)["allowed"]
    denied = scope_allows("https://admin.example.com/", scope)
    assert not denied["allowed"] and "denied" in denied["reason"]
    assert not scope_allows("https://other.com/", scope)["allowed"]
    for bad in ("allow:\n  - example.com\nextra: true\n",
                "allow: [example.com]\n",
                "deny:\n  - example.com\n",
                "allow:\n  - not a host!!\n"):
        with pytest.raises(ValueError):
            parse_scope_yaml(bad)


def test_evidence_report_validated_only():
    report = evidence_report(
        [FINDING], [{**SECRET, "reason": "no demonstration"}])
    assert "Validated findings (1)" in report
    assert "injection-sql" in report and "A03:2021" in report
    assert "Unvalidated candidates (1)" in report
    assert "not confirmed vulnerabilities" in report
    # The unvalidated secret must not appear as a validated section.
    assert "### secret-api-key" not in report


# ------------------------------------------------------------- routes/C23

@pytest.fixture
def client(tmp_path, monkeypatch):
    os.environ["CHROMA_DB_PATH"] = str(tmp_path / "chroma")
    import backend.rag as rag_mod
    importlib.reload(rag_mod)
    rag_mod._client = None
    rag_mod._collection = None
    from backend import memory as memory_mod
    memory_mod.reset_memory_for_testing()
    from backend.config import settings
    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/t.db")
    monkeypatch.setattr(settings, "FEATURE_LEARNING", True)
    import backend.api_routes.memory_research_routes  # noqa: F401
    import backend.learn.progress  # noqa: F401 — registers learner_progress
    from backend.database import Base, get_engine, reset_engine_for_testing
    reset_engine_for_testing()
    import asyncio

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    from backend.main import create_app
    from fastapi.testclient import TestClient
    return TestClient(create_app())


def _auth(client, username="p8r_user"):
    creds = {"username": username, "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else \
        client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def test_routes_research_security_progress(client):
    h = _auth(client)
    r = client.post("/api/research/clarify",
                    json={"question": "best one?"}, headers=h)
    assert r.status_code == 200 and not r.json()["ready"]
    r = client.get("/api/research/focuses", headers=h)
    assert [f["focus"] for f in r.json()["focuses"]] == [
        "web", "discussions", "academic", "news", "docs"]
    r = client.post("/api/research/double-check", json={
        "text": "The battery charges in 30 minutes in winter conditions.",
        "sources": [{"source_id": "s1", "text":
                     "battery charges 30 minutes winter conditions lab"}]},
        headers=h)
    assert r.json()["claims"][0]["verdict"] == "supported"
    r = client.post("/api/research/double-check",
                    json={"text": "Some claim with enough words here."},
                    headers=h)
    assert r.status_code == 422

    r = client.post("/api/security-review/export",
                    json={"findings": [FINDING], "format": "sarif"}, headers=h)
    assert r.json()["sarif"]["version"] == "2.1.0"
    r = client.post("/api/security-review/export",
                    json={"findings": [], "format": "nope"}, headers=h)
    assert r.status_code == 422
    r = client.post("/api/security-review/scope-check", json={
        "scope_yaml": "allow:\n  - example.com\n",
        "targets": ["https://example.com", "https://evil.com"]}, headers=h)
    assert [x["allowed"] for x in r.json()["results"]] == [True, False]
    r = client.post("/api/security-review/evidence-report", json={
        "validated": [FINDING], "unvalidated": []}, headers=h)
    assert "Validated findings (1)" in r.json()["report_markdown"]

    # Learner progress: upsert, sticky completion, summary, isolation.
    r = client.post("/api/learn/progress", json={
        "kind": "lesson", "topic": "Photosynthesis", "position": 120,
        "position_label": "scene 3"}, headers=h)
    assert r.status_code == 200 and not r.json()["completed"]
    r = client.post("/api/learn/progress", json={
        "kind": "lesson", "topic": "photosynthesis", "position": 300,
        "completed": True, "score": 0.8}, headers=h)
    assert r.json()["completed"] and r.json()["score"] == 0.8
    r = client.post("/api/learn/progress", json={
        "kind": "lesson", "topic": "Photosynthesis", "position": 10},
        headers=h)
    assert r.json()["completed"], "completion must be sticky"
    r = client.post("/api/learn/progress", json={
        "kind": "bogus", "topic": "X"}, headers=h)
    assert r.status_code == 422
    r = client.get("/api/learn/progress", headers=h)
    body = r.json()
    assert body["summary"]["total"] == 1
    assert body["summary"]["completed"] == 1
    assert body["summary"]["completion_rate"] == 1.0
    assert body["summary"]["resume"] == []
    # Single-account app: unauthenticated progress access is refused.
    from backend.main import create_app
    from fastapi.testclient import TestClient
    assert TestClient(create_app()).get(
        "/api/learn/progress").status_code in (401, 403)
    r = client.get("/api/research/suggestions?q=photo", headers=h)
    assert r.status_code == 200 and "suggestions" in r.json()
