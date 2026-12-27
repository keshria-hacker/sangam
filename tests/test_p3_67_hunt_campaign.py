"""Phase 3 P3-67: multi-agent pentest orchestration (#30, patterns only).

Covers, against the real app + temp sqlite DB where a route is
involved (no mocks except the test DB itself and a spy Chroma
collection for the recall ladder):

* scope gate: no scope / third-party kind / allowlist-less host
  target refused (422); own-code and matching-allowlist scopes
  accepted; out-of-scope brain endpoints refused, never added;
* stage machine: fixed order only, skipped stages rejected, a
  paused campaign resumes from its last completed stage (never
  from ``new``), and a done campaign cannot advance;
* brain: an endpoint added twice is one row (second add returns
  the existing row), identity is host-normalised;
* 7-Question Gate: each of the 7 questions individually — a finding
  failing exactly one question is held as ``gated`` with that
  question listed; a finding passing all 7 is reportable; the gate
  is a fixed constant of 7 (the source's actual seven, verified
  from the repo's validator.md — see hunt_campaign.py);
* chain: valid over validated findings with weakest-link severity
  stated; unvalidated or gated links rejected; chains carry
  ``analytic_only`` and there is no execution path;
* dupcheck: a duplicate of an existing SecurityFinding is marked
  duplicate with the original ref, never a new finding;
* learn: learn records written at the learn stage, and the
  campaign run closing as ``done`` records the successful approach
  in run-memory through the P3-64 finish_run seam (no change to
  run_memory.py);
* RAG ladder: semantic serving records mode ``semantic``; with
  Chroma empty, FTS serves and records ``fts``; with FTS unable to
  serve, keyword serves and records ``keyword``; nothing found
  returns [] with mode ``none``; the FTS index rebuilds when the
  pool changes;
* dry-run gate: the plan changes nothing (state diff before/after
  is empty); execution without confirmation refused; execution
  with confirmation executes exactly the plan's operations;
* render check: rendered copies match the canonical report; a
  tampered copy fails with the diverging fields listed;
* full campaign walk through the API: create -> sync -> brain-init
  -> analyze -> surface -> hunt -> validate -> triage -> chain ->
  report -> dupcheck -> submit -> learn, with the campaign visible
  as run steps on its AgentRun row.
"""
from __future__ import annotations

import asyncio
import importlib
import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

import backend.hunt_campaign as hc  # noqa: E402
from backend import agent_templates  # noqa: E402
from backend.api_routes import hunt_campaign_routes  # noqa: E402,F401
from backend.config import settings  # noqa: E402
from backend.database import (  # noqa: E402
    AsyncSessionLocal,
    Base,
    get_engine,
    reset_engine_for_testing,
)
from backend.main import create_app  # noqa: E402
from backend.memory.fts_index import (  # noqa: E402
    build_fts,
    fts_search,
    keyword_search,
    pick_ladder_mode,
    pool_fingerprint,
    search_pool,
)
from backend.memory.retrieval import recall_with_mode  # noqa: E402

USER = "p367_user"

SQLI_AND_EVAL_CODE = (
    "def get_user(name):\n"
    "    q = f\"SELECT * FROM users WHERE name = '{name}'\"\n"
    "    return cursor.execute(q).fetchall()\n"
    "result = eval(user_input)\n"
)


def _gate_evidence(**over):
    evidence = {
        "evidence": "cursor.execute(f\"SELECT * FROM users WHERE name = '{name}'\")",
        "demonstrated": True,
        "excluded_impact_type": False,
        "in_scope": True,
        "requires_privileged_access": False,
        "already_known": False,
        "impact_proved": True,
        "never_submit_class": "",
    }
    evidence.update(over)
    return evidence


# ---------------------------------------------------------------------------
# Scope gate (pure)
# ---------------------------------------------------------------------------


def test_scope_own_code_accepted():
    scope = hc.validate_scope({"kind": "own-code", "target": "mainfiles/backend"})
    assert scope == {"kind": "own-code", "target": "mainfiles/backend",
                     "allowlist": []}


def test_scope_own_system_matching_allowlist_accepted():
    scope = hc.validate_scope({
        "kind": "own-system", "target": "https://api.example.com",
        "allowlist": ["api.example.com"]})
    assert scope["kind"] == "own-system"


def test_scope_allowlisted_target_accepted():
    scope = hc.validate_scope({
        "kind": "allowlisted", "target": "https://app.example.com:8443",
        "allowlist": ["app.example.com:8443"]})
    assert scope["allowlist"] == ["app.example.com:8443"]


def test_scope_missing_refused():
    with pytest.raises(ValueError, match="explicit scope record"):
        hc.validate_scope(None)
    with pytest.raises(ValueError, match="explicit scope record"):
        hc.validate_scope({})


def test_scope_third_party_kind_refused():
    for kind in ("third-party", "external", "public"):
        with pytest.raises(ValueError, match="refused"):
            hc.validate_scope({"kind": kind, "target": "https://evil.test",
                               "allowlist": ["evil.test"]})


def test_scope_unknown_kind_refused():
    with pytest.raises(ValueError, match="unknown scope kind"):
        hc.validate_scope({"kind": "whatever", "target": "x"})


def test_scope_host_target_without_allowlist_refused():
    with pytest.raises(ValueError, match="allowlist proof"):
        hc.validate_scope({"kind": "own-system",
                           "target": "https://api.example.com"})
    with pytest.raises(ValueError, match="allowlist proof"):
        hc.validate_scope({"kind": "allowlisted",
                           "target": "https://api.example.com",
                           "allowlist": []})


def test_scope_host_target_not_matching_allowlist_refused():
    with pytest.raises(ValueError, match="does not match the allowlist"):
        hc.validate_scope({
            "kind": "allowlisted", "target": "https://other.example.com",
            "allowlist": ["api.example.com"]})


def test_scope_allows_endpoint_rules():
    own_code = {"kind": "own-code", "target": "mainfiles/backend",
                "allowlist": []}
    assert hc.scope_allows_endpoint(own_code, "file", "mainfiles/backend/api.py")
    assert not hc.scope_allows_endpoint(own_code, "file", "other/code.py")
    own_sys = {"kind": "own-system", "target": "https://api.example.com",
               "allowlist": ["api.example.com"]}
    assert hc.scope_allows_endpoint(own_sys, "endpoint",
                                    "https://api.example.com/users")
    assert not hc.scope_allows_endpoint(own_sys, "endpoint",
                                        "https://other.example.com/")


# ---------------------------------------------------------------------------
# Stage machine (pure)
# ---------------------------------------------------------------------------


def test_stage_order_is_the_source_workflow():
    assert hc.CAMPAIGN_STAGES == (
        "new", "sync", "brain-init", "analyze", "surface", "hunt",
        "validate", "chain", "report", "dupcheck", "submit", "learn",
    )


def test_stage_transition_advances_one_step_only():
    hc.validate_transition("new", "sync")
    hc.validate_transition("hunt", "validate")
    hc.validate_transition("submit", "learn")


def test_stage_transition_skip_rejected():
    with pytest.raises(ValueError, match="invalid stage transition"):
        hc.validate_transition("new", "hunt")
    with pytest.raises(ValueError, match="invalid stage transition"):
        hc.validate_transition("surface", "surface")
    with pytest.raises(ValueError, match="already at the final stage"):
        hc.validate_transition("learn", "submit")
    with pytest.raises(ValueError, match="unknown current stage"):
        hc.validate_transition("nope", "sync")


def test_brain_identity_normalises_host_and_paths():
    assert hc.brain_identity("endpoint", "HTTPS://API.Example.COM/users") == (
        "endpoint", "api.example.com/users")
    assert hc.brain_identity("file", "a\\b\\c.py") == ("file", "a/b/c.py")
    assert hc.brain_fingerprint("endpoint", "https://api.example.com/x") == \
        hc.brain_fingerprint("endpoint", "HTTPS://API.EXAMPLE.COM/x")
    assert hc.brain_fingerprint("endpoint", "https://api.example.com/x") != \
        hc.brain_fingerprint("endpoint", "https://api.example.com/y")


# ---------------------------------------------------------------------------
# 7-Question Gate (pure)
# ---------------------------------------------------------------------------


def test_gate_is_fixed_at_seven_questions():
    assert len(hc.GATE_QUESTIONS) == 7
    assert [q["id"] for q in hc.GATE_QUESTIONS] == [
        "Q1", "Q2", "Q3", "Q4", "Q5", "Q6", "Q7"]
    assert all(q["question"] and q["source"] for q in hc.GATE_QUESTIONS)


def test_gate_all_pass_is_pass():
    result = hc.apply_gate(_gate_evidence())
    assert result == {"passed": True, "failed": [], "decision": "PASS"}


@pytest.mark.parametrize("failing,question", [
    ({"evidence": ""}, "Q1"),
    ({"demonstrated": False}, "Q1"),
    ({"excluded_impact_type": True}, "Q2"),
    ({"in_scope": False}, "Q3"),
    ({"requires_privileged_access": True}, "Q4"),
    ({"already_known": True}, "Q5"),
    ({"impact_proved": False}, "Q6"),
    ({"never_submit_class": "self-xss"}, "Q7"),
])
def test_gate_each_question_alone_holds_the_finding(failing, question):
    result = hc.apply_gate(_gate_evidence(**failing))
    assert result["passed"] is False
    assert result["failed"] == [question]
    assert result["decision"] == f"KILL {question}"


def test_gate_first_no_kills_and_lists_every_failure():
    result = hc.apply_gate(_gate_evidence(
        demonstrated=False, in_scope=False, impact_proved=False))
    assert result["failed"] == ["Q1", "Q3", "Q6"]
    assert result["decision"] == "KILL Q1"


def test_gate_evidence_from_validated_finding_passes():
    finding = {"rule": "injection-sql", "evidence": "q = f\"SELECT ...\"",
               "validation_status": "validated"}
    result = hc.apply_gate(hc.gate_evidence_from_finding(finding))
    assert result["passed"] is True


def test_gate_evidence_from_scan_only_candidate_fails_q1_q6():
    finding = {"rule": "injection-sql", "evidence": "q = f\"SELECT ...\"",
               "validation_status": "candidate"}
    result = hc.apply_gate(hc.gate_evidence_from_finding(finding))
    assert result["failed"] == ["Q1", "Q6"]


def test_gate_evidence_secret_finding_counts_as_demonstrated():
    # A PoC would need to use the secret itself (P3-14 forbids it),
    # so the scanner evidence IS the demonstration for secrets.
    finding = {"rule": "secret-github-token",
               "evidence": "token = \"[REDACTED]\"",
               "validation_status": "unvalidated"}
    result = hc.apply_gate(hc.gate_evidence_from_finding(finding))
    assert result["passed"] is True


def test_gate_stored_flags_cannot_fake_a_demonstration():
    finding = {"rule": "injection-sql", "evidence": "q = f\"SELECT ...\"",
               "validation_status": "candidate",
               "gate_evidence": {"demonstrated": True,
                                 "impact_proved": True}}
    result = hc.apply_gate(hc.gate_evidence_from_finding(finding))
    assert result["failed"] == ["Q1", "Q6"]


def test_batch_triage_triages_every_finding():
    findings = [
        {"id": "f1", "rule": "injection-sql", "evidence": "e1",
         "validation_status": "validated"},
        {"id": "f2", "rule": "injection-sql", "evidence": "e2",
         "validation_status": "candidate"},
    ]
    results = hc.triage_findings(findings)
    assert [r["gate_status"] for r in results] == ["reportable", "gated"]
    assert results[1]["gate"]["failed"] == ["Q1", "Q6"]


# ---------------------------------------------------------------------------
# Chain building (pure)
# ---------------------------------------------------------------------------


def _link(fid, severity="high", confidence=0.9, validated=True,
          reportable=True):
    return {
        "id": fid, "title": f"finding {fid}", "rule": "injection-sql",
        "severity": severity, "confidence": confidence,
        "validation_status": "validated" if validated else "unvalidated",
        "gate_status": "reportable" if reportable else "gated",
    }


def test_chain_valid_carries_weakest_link():
    chain = hc.build_chain([_link("a", "critical", 0.9),
                            _link("b", "high", 0.7)])
    assert chain["links"] == ["a", "b"]
    assert chain["severity"] == "high"
    assert chain["confidence"] == 0.7
    assert chain["analytic_only"] is True
    assert chain["executed"] is False
    assert chain["summary"] == "finding a -> finding b"


def test_chain_unvalidated_link_rejected():
    with pytest.raises(ValueError, match="not validated"):
        hc.build_chain([_link("a"), _link("b", validated=False)])


def test_chain_gated_link_rejected():
    with pytest.raises(ValueError, match="did not pass the gate"):
        hc.build_chain([_link("a"), _link("b", reportable=False)])


def test_chain_needs_two_links():
    with pytest.raises(ValueError, match="at least two"):
        hc.build_chain([_link("a")])
    with pytest.raises(ValueError, match="at least two"):
        hc.build_chain([])


def test_chain_has_no_execution_path():
    # Chains are analytic only: no function in the module executes
    # one, and the built chain records that it was not executed.
    assert not hasattr(hc, "execute_chain")
    assert not hasattr(hc, "run_chain")
    assert not hasattr(hc, "execute")


# ---------------------------------------------------------------------------
# Dupcheck (pure)
# ---------------------------------------------------------------------------


def test_dupcheck_campaign_internal_match():
    finding = {"id": "new", "rule": "injection-sql", "file": "app.py",
               "line": 3, "title": "injection-sql in app.py",
               "evidence": "q = f\"SELECT\""}
    existing = [{"id": "old", "rule": "injection-sql", "file": "app.py",
                 "line": 3, "title": "injection-sql in app.py",
                 "evidence": "q = f\"SELECT\""}]
    result = hc.dupcheck_finding(finding, existing, [])
    assert result == {"duplicate": True, "original_ref": "campaign:old"}


def test_dupcheck_security_finding_title_match():
    finding = {"id": "new", "rule": "injection-sql", "file": "app.py",
               "line": 9, "title": "SQLi in login",
               "evidence": "different evidence"}
    security = [{"id": "sf1", "title": "SQLi in login",
                 "evidence": "other evidence"}]
    result = hc.dupcheck_finding(finding, [], security)
    assert result == {"duplicate": True, "original_ref": "security-finding:sf1"}


def test_dupcheck_security_finding_evidence_match():
    finding = {"id": "new", "rule": "injection-sql", "file": "app.py",
               "line": 9, "title": "something else",
               "evidence": "q = f\"SELECT\""}
    security = [{"id": "sf1", "title": "unrelated",
                 "evidence": "q = f\"SELECT\""}]
    result = hc.dupcheck_finding(finding, [], security)
    assert result["duplicate"] is True


def test_dupcheck_no_match_is_not_a_duplicate():
    finding = {"id": "new", "rule": "injection-sql", "file": "app.py",
               "line": 3, "title": "fresh", "evidence": "fresh evidence"}
    result = hc.dupcheck_finding(finding, [], [])
    assert result == {"duplicate": False, "original_ref": None}


# ---------------------------------------------------------------------------
# Dry-run gate (pure)
# ---------------------------------------------------------------------------


def test_dry_run_plan_validates_operations():
    ops = hc.validate_plan_operations(["clear_brain", {"op": "delete_campaign"}])
    assert ops == [{"op": "clear_brain"}, {"op": "delete_campaign"}]
    assert all("description" in item for item in hc.plan_summary(ops))


def test_dry_run_plan_rejects_unknown_and_empty():
    with pytest.raises(ValueError, match="unknown dry-run operation"):
        hc.validate_plan_operations(["rm -rf /"])
    with pytest.raises(ValueError, match="at least one operation"):
        hc.validate_plan_operations([])
    with pytest.raises(ValueError, match="at least one operation"):
        hc.validate_plan_operations(None)


# ---------------------------------------------------------------------------
# Canonical report render + drift check (pure)
# ---------------------------------------------------------------------------


def _report():
    return {
        "campaign_id": "hc-1", "name": "demo",
        "scope": {"kind": "own-code", "target": "mainfiles/backend"},
        "stages": ["new", "sync", "surface"],
        "findings": [{"id": "f1", "title": "injection-sql in app.py",
                      "severity": "high", "status": "reportable"}],
        "chains": [{"summary": "finding a -> finding b",
                    "severity": "high"}],
        "learn": [{"approach": "scan then PoC", "outcome": "done"}],
    }


def test_render_json_is_canonical():
    rendered = hc.render_report(_report(), "json")
    assert json.loads(rendered) == _report()
    assert json.loads(rendered)["name"] == "demo"


def test_render_markdown_and_html_cover_findings_chains_learn():
    md = hc.render_report(_report(), "markdown")
    assert "injection-sql in app.py" in md
    assert "finding a -> finding b" in md
    assert "scan then PoC" in md
    html = hc.render_report(_report(), "html")
    assert "injection-sql in app.py" in html
    with pytest.raises(ValueError, match="unknown report format"):
        hc.render_report(_report(), "pdf")


def test_render_check_matches_and_tamper_fails():
    report = _report()
    rendered = hc.render_report(report, "json")
    assert hc.check_render(report, rendered, "json") == {
        "matches": True, "diverging_fields": []}
    tampered = json.loads(rendered)
    tampered["findings"][0]["severity"] = "low"
    result = hc.check_render(report, json.dumps(tampered), "json")
    assert result["matches"] is False
    assert any("findings[0].severity" in field
               for field in result["diverging_fields"])
    md = hc.render_report(report, "markdown")
    tampered_md = md.replace("injection-sql in app.py", "injection-sql in x.py")
    result = hc.check_render(report, tampered_md, "markdown")
    assert result["matches"] is False
    assert any(field.startswith("line ") for field in result["diverging_fields"])
    assert hc.check_render(report, "not json at all", "json")["matches"] is False


# ---------------------------------------------------------------------------
# FTS / keyword ladder (pure)
# ---------------------------------------------------------------------------


def test_fts_search_serves_token_and_prefix_hits():
    conn = build_fts([("a", "the quick brown fox"),
                      ("b", "lazy dog sleeps")])
    assert fts_search(conn, "quick") == ["a"]
    assert fts_search(conn, "qui") == ["a"]
    assert fts_search(conn, "elephant") == []


def test_fts_query_cannot_inject_syntax():
    conn = build_fts([("a", "hello world")])
    # Quotes, parens, colons and operators are stripped to bare
    # terms; the query runs and finds the doc, never errors.
    assert fts_search(conn, '"hello" OR (world):*') == ["a"]
    assert fts_search(conn, "!!!") == []


def test_keyword_fallback_catches_token_boundary_hits():
    docs = [("a", "hello-world bridge"), ("b", "unrelated text")]
    # "ello-orld" is not an FTS prefix of any token (FTS splits on
    # "-"), but it is a substring of the doc text, so the local
    # keyword rung serves it.
    assert keyword_search(docs, "ello-orld") == ["a"]
    assert keyword_search(docs, "bridge") == ["a"]
    assert keyword_search(docs, "missing") == []


def test_search_pool_fts_first_then_keyword_then_none():
    docs = [("a", "hello-world bridge"), ("b", "unrelated text")]
    ids, mode = search_pool(docs, "hello")
    assert mode == "fts" and ids == ["a"]
    ids, mode = search_pool(docs, "ello-orld")
    assert mode == "keyword" and ids == ["a"]
    ids, mode = search_pool(docs, "zzzz")
    assert (ids, mode) == ([], "none")
    assert search_pool([], "hello") == ([], "none")


def test_search_pool_rebuilds_when_the_pool_changes():
    first = [("a", "alpha beta")]
    assert search_pool(first, "alpha") == (["a"], "fts")
    changed = [("a", "alpha beta"), ("b", "alpha gamma")]
    ids, mode = search_pool(changed, "gamma")
    assert mode == "fts" and ids == ["b"]
    # The fingerprint is content-based, so the old pool cannot leak
    # into a new search.
    assert pool_fingerprint(first) != pool_fingerprint(changed)


def test_pick_ladder_mode_order():
    assert pick_ladder_mode(["s"], ["f"], ["k"]) == (["s"], "semantic")
    assert pick_ladder_mode([], ["f"], ["k"]) == (["f"], "fts")
    assert pick_ladder_mode([], [], ["k"]) == (["k"], "keyword")
    assert pick_ladder_mode([], [], []) == ([], "none")


# ---------------------------------------------------------------------------
# recall_with_mode (spy Chroma collection)
# ---------------------------------------------------------------------------


def _meta(**over):
    now = datetime.now(UTC).isoformat()
    meta = {
        "kind": "episodic", "chat_id": "", "user_id": "alice",
        "importance": 0.5, "created_at": now,
        "last_accessed": now, "access_count": 0,
        "room": "default", "drawer": "general",
    }
    meta.update(over)
    return meta


class _SpyCollection:
    """query() returns nothing (semantic miss); get() returns the pool."""

    def __init__(self, pool_rows):
        self.pool_rows = pool_rows
        self.meta_by_id = {r[0]: dict(r[2]) for r in pool_rows}

    def count(self):
        return len(self.pool_rows)

    def query(self, **_kwargs):
        return {"ids": [[]], "documents": [[]], "metadatas": [[]],
                "distances": [[]]}

    def get(self, _where=None, limit=None, include=None,
            where_document=None, **_kwargs):
        rows = list(self.pool_rows)
        if where_document:
            ors = where_document.get("$or", [where_document])
            terms = [c["$contains"] for c in ors if "$contains" in c]
            rows = [r for r in rows if any(t in r[1] for t in terms)]
        if limit is not None:
            rows = rows[:limit]
        out: dict = {"ids": [r[0] for r in rows]}
        if include is None or "documents" in (include or []):
            out["documents"] = [r[1] for r in rows]
        if include is None or "metadatas" in (include or []):
            out["metadatas"] = [dict(r[2]) for r in rows]
        return out


@pytest.fixture
def _spy(monkeypatch):
    import backend.memory.retrieval as retrieval_mod
    import backend.memory.store as store_mod

    pool = [
        ("mem-a", "the quasiflobber deployment checklist",
         _meta(user_id="alice")),
        ("mem-b", "hello-world bridge notes", _meta(user_id="alice")),
    ]
    spy = _SpyCollection(pool)
    monkeypatch.setattr(store_mod, "_collection", spy)
    monkeypatch.setattr(retrieval_mod, "_get_collection", lambda: spy)
    return spy


def test_recall_with_mode_fts_serves_when_semantic_misses(_spy):
    records, mode = asyncio.run(recall_with_mode(
        "quasiflobber", user_id="alice", top_k=3, touch=False))
    assert mode == "fts"
    assert [r.id for r in records] == ["mem-a"]
    assert all(r.retrieval_mode == "fts" for r in records)


def test_recall_with_mode_keyword_serves_when_fts_cannot(_spy):
    records, mode = asyncio.run(recall_with_mode(
        "ello-orld", user_id="alice", top_k=3, touch=False))
    assert mode == "keyword"
    assert [r.id for r in records] == ["mem-b"]
    assert all(r.retrieval_mode == "keyword" for r in records)


def test_recall_with_mode_nothing_found_is_none(_spy):
    records, mode = asyncio.run(recall_with_mode(
        "zzzzqqq", user_id="alice", top_k=3, touch=False))
    assert (records, mode) == ([], "none")


# ---------------------------------------------------------------------------
# API (TestClient, real app + temp sqlite DB)
# ---------------------------------------------------------------------------


def _api_client(tmp_path, monkeypatch):
    os.environ["CHROMA_DB_PATH"] = str(tmp_path / "chroma")
    import backend.rag as rag_mod

    importlib.reload(rag_mod)
    rag_mod._client = None
    rag_mod._collection = None
    from backend import memory as memory_mod

    memory_mod.reset_memory_for_testing()
    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/test.db")
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


@pytest.fixture
def env(tmp_path, monkeypatch):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    monkeypatch.setattr(settings, "WORKSPACE_ROOT", workspace)
    return {"client": _api_client(tmp_path, monkeypatch)}


def _auth_headers(client, username=USER):
    creds = {"username": username, "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post(
        "/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _create_campaign(client, headers, scope=None, name="demo hunt"):
    scope = scope or {"kind": "own-code", "target": "mainfiles/backend"}
    r = client.post("/api/hunt-campaigns", json={"name": name, "scope": scope},
                    headers=headers)
    assert r.status_code == 201, r.text
    return r.json()


def _approve_engagement(client, headers, cid):
    """RAA-G: probe stages need a shown + approved plan first."""
    r = client.post(f"/api/hunt-campaigns/{cid}/engagement-plan", json={
        "confirm_own_or_authorized": True,
        "confirm_no_third_party": True,
        "confirm_defensive_only": True,
        "checks": ["static-scan", "poc-validate"],
        "stop_conditions": "Stop at the first confirmed problem.",
    }, headers=headers)
    assert r.status_code == 200, r.text
    plan_hash = r.json()["engagement"]["plan_hash"]
    r = client.post(
        f"/api/hunt-campaigns/{cid}/engagement-plan/approve",
        json={"confirm": True, "plan_hash": plan_hash}, headers=headers)
    assert r.status_code == 200, r.text


def _advance(client, headers, cid, stage, payload=None,  # noqa: PLR0917 — test helper mirrors the route's arg list
             resume=False):
    if stage in ("surface", "hunt", "validate"):
        _approve_engagement(client, headers, cid)
    body = {"to_stage": stage, "payload": payload or {}}
    if resume:
        body["resume"] = True
    return client.post(f"/api/hunt-campaigns/{cid}/advance", json=body,
                       headers=headers)


def test_api_create_campaign_scope_refusals(env):
    client = env["client"]
    headers = _auth_headers(client)
    # No scope at all (missing kind/target) -> 422.
    r = client.post("/api/hunt-campaigns",
                    json={"name": "x", "scope": {"kind": "", "target": ""}},
                    headers=headers)
    assert r.status_code == 422
    # Third-party target without allowlist proof -> 422.
    r = client.post("/api/hunt-campaigns", json={
        "name": "x",
        "scope": {"kind": "third-party", "target": "https://evil.test"}},
        headers=headers)
    assert r.status_code == 422
    # Host target with a non-matching allowlist -> 422.
    r = client.post("/api/hunt-campaigns", json={
        "name": "x",
        "scope": {"kind": "allowlisted",
                  "target": "https://other.example.com",
                  "allowlist": ["api.example.com"]}},
        headers=headers)
    assert r.status_code == 422
    # Own code -> 201, stage "new", run created.
    data = _create_campaign(client, headers)
    assert data["current_stage"] == "new"
    assert data["stages"] == ["new"]
    assert data["run_id"]


def test_api_stage_machine_rejects_skips_and_pause_resume(env):
    client = env["client"]
    headers = _auth_headers(client)
    data = _create_campaign(client, headers)
    cid = data["id"]
    r = _advance(client, headers, cid, "hunt")
    assert r.status_code == 422
    assert "invalid stage transition" in r.text
    r = _advance(client, headers, cid, "sync", {"endpoints": []})
    assert r.status_code == 200, r.text
    assert r.json()["current_stage"] == "sync"
    # Pause, then advance without resume is refused...
    r = client.post(f"/api/hunt-campaigns/{cid}/advance",
                    json={"pause": True}, headers=headers)
    assert r.status_code == 200
    assert r.json()["status"] == "paused"
    r = _advance(client, headers, cid, "brain-init", {"endpoints": []})
    assert r.status_code == 422
    assert "paused" in r.text
    # ...and with resume it continues from the last completed stage.
    r = _advance(client, headers, cid, "brain-init", {"endpoints": []},
                 resume=True)
    assert r.status_code == 200, r.text
    assert r.json()["current_stage"] == "brain-init"
    assert r.json()["status"] == "active"


def test_api_brain_dedup_and_out_of_scope(env):
    client = env["client"]
    headers = _auth_headers(client)
    data = _create_campaign(client, headers)
    cid = data["id"]
    body = {"kind": "file", "identifier": "mainfiles/backend/api.py"}
    r = client.post(f"/api/hunt-campaigns/{cid}/brain", json=body, headers=headers)
    assert r.status_code == 201, r.text
    first = r.json()
    assert first["created"] is True
    r = client.post(f"/api/hunt-campaigns/{cid}/brain", json=body, headers=headers)
    assert r.status_code == 201
    assert r.json()["created"] is False
    assert r.json()["id"] == first["id"]
    # Outside the scope record: refused, never silently added.
    r = client.post(f"/api/hunt-campaigns/{cid}/brain",
                    json={"kind": "file", "identifier": "other/code.py"},
                    headers=headers)
    assert r.status_code == 422
    detail = client.get(f"/api/hunt-campaigns/{cid}", headers=headers).json()
    assert len(detail["brain"]) == 1


def test_api_full_campaign_walk(env):
    client = env["client"]
    headers = _auth_headers(client)
    data = _create_campaign(client, headers)
    cid = data["id"]
    run_id = data["run_id"]

    # sync + brain-init: endpoints land in the brain.
    r = _advance(client, headers, cid, "sync", {"endpoints": [
        {"kind": "file", "identifier": "mainfiles/backend/api.py"}]})
    assert r.status_code == 200, r.text
    assert len(r.json()["brain"]) == 1
    r = _advance(client, headers, cid, "brain-init", {"endpoints": []})
    assert r.status_code == 200, r.text
    r = _advance(client, headers, cid, "analyze",
                 {"note": "API surface first"})
    assert r.status_code == 200, r.text

    # surface + hunt: the P3-7 scanner finds SQLi + eval candidates.
    scan_payload = {"code": SQLI_AND_EVAL_CODE, "filename": "app.py"}
    r = _advance(client, headers, cid, "surface", scan_payload)
    assert r.status_code == 200, r.text
    assert len(r.json()["findings"]) == 2
    r = _advance(client, headers, cid, "hunt", scan_payload)
    assert r.status_code == 200, r.text
    assert len(r.json()["findings"]) == 2  # re-scan dedups

    # validate: the P3-14 PoC review validates both candidates.
    r = _advance(client, headers, cid, "validate", scan_payload)
    assert r.status_code == 200, r.text
    validated = [f for f in r.json()["findings"]
                 if f["validation_status"] == "validated"]
    assert len(validated) == 2
    assert all(f["cvss_score"] == 9.8 for f in validated)

    # triage: both pass the gate and are reportable.
    r = client.post(f"/api/hunt-campaigns/{cid}/triage", headers=headers)
    assert r.status_code == 200, r.text
    assert r.json()["passed"] == 2
    assert r.json()["gated"] == []
    detail = client.get(f"/api/hunt-campaigns/{cid}", headers=headers).json()
    assert all(f["gate_status"] == "reportable"
               for f in detail["findings"])

    # chain: two validated findings chain with weakest-link severity.
    links = [f["id"] for f in detail["findings"]]
    r = client.post(f"/api/hunt-campaigns/{cid}/chains",
                    json={"links": links}, headers=headers)
    assert r.status_code == 201, r.text
    chain = r.json()
    assert chain["severity"] == "critical"
    assert chain["analytic_only"] is True
    assert chain["executed"] is False
    r = _advance(client, headers, cid, "chain", {"links": links})
    assert r.status_code == 200, r.text

    # report: canonical report renders.
    r = _advance(client, headers, cid, "report")
    assert r.status_code == 200, r.text
    assert r.json()["has_report"] is True

    # Seed a SecurityFinding duplicating the SQLi finding, then
    # dupcheck: it is marked duplicate with the original ref.
    def _seed_duplicate():
        async def _insert():
            from backend.models import User
            from backend.security_guardrails import SecurityFinding, SecurityRun

            async with AsyncSessionLocal() as db:
                user_row = (await db.execute(
                    select(User).where(User.username == USER)
                )).scalars().first()
                db.add(SecurityRun(
                    id="sec-run-dup", user_id=user_row.id,
                    target="mainfiles/backend", status="done"))
                await db.commit()
            async with AsyncSessionLocal() as db:
                db.add(SecurityFinding(
                    id="sec-finding-dup", run_id="sec-run-dup",
                    user_id=user_row.id, title="injection-sql in app.py",
                    severity="critical", status="candidate",
                    evidence="q = f\"SELECT * FROM users\""))
                await db.commit()

        asyncio.run(_insert())

    _seed_duplicate()
    r = _advance(client, headers, cid, "dupcheck")
    assert r.status_code == 200, r.text
    detail = client.get(f"/api/hunt-campaigns/{cid}", headers=headers).json()
    dupes = [f for f in detail["findings"] if f["status"] == "duplicate"]
    assert len(dupes) == 1
    assert dupes[0]["duplicate_of"] == "security-finding:sec-finding-dup"
    assert dupes[0]["rule"] == "injection-sql"

    # submit: only the reportable finding submits; the duplicate and
    # any gated finding are never reported.
    r = _advance(client, headers, cid, "submit")
    assert r.status_code == 200, r.text
    detail = client.get(f"/api/hunt-campaigns/{cid}", headers=headers).json()
    submitted = [f for f in detail["findings"]
                 if f["status"] == "submitted"]
    assert len(submitted) == 1
    assert submitted[0]["rule"] == "injection-eval"

    # learn: the approach is recorded and the campaign run closes
    # as done — run-memory records the successful approach (P3-64
    # seam, no change to run_memory.py).
    r = _advance(client, headers, cid, "learn",
                 {"approach": "scan then PoC then gate", "outcome": "done"})
    assert r.status_code == 200, r.text
    detail = client.get(f"/api/hunt-campaigns/{cid}", headers=headers).json()
    assert detail["status"] == "done"
    assert detail["current_stage"] == "learn"
    assert len(detail["learn"]) == 1
    assert detail["learn"][0]["run_memory_recorded"] is True
    memory = client.get(f"/api/runs/{run_id}/summary", headers=headers).json()
    assert memory.get("approach") is not None
    assert memory["approach"]["source_run_id"] == run_id

    # The campaign is visible as run steps on its AgentRun row.
    async def _read_run():
        from backend.models import AgentRun

        async with AsyncSessionLocal() as db:
            row = await db.get(AgentRun, run_id)
            return row.status, json.loads(row.steps_json or "[]")

    status, steps = asyncio.run(_read_run())
    assert status == "done"
    stage_steps = [s for s in steps if s.get("kind") == "stage"]
    assert [s["stage"] for s in stage_steps] == list(hc.CAMPAIGN_STAGES)

    # A done campaign cannot advance or take new findings.
    r = _advance(client, headers, cid, "learn",
                 {"approach": "again", "outcome": "done"})
    assert r.status_code == 422


def test_api_gated_finding_is_held_not_reported(env):
    client = env["client"]
    headers = _auth_headers(client)
    data = _create_campaign(client, headers)
    cid = data["id"]
    # A scan-only candidate (no PoC run) fails Q1/Q6 at triage.
    r = client.post(f"/api/hunt-campaigns/{cid}/findings", json={
        "title": "injection-sql in app.py", "rule": "injection-sql",
        "file": "app.py", "line": 3, "severity": "high",
        "evidence": "q = f\"SELECT\""}, headers=headers)
    assert r.status_code == 201, r.text
    r = client.post(f"/api/hunt-campaigns/{cid}/triage", headers=headers)
    assert r.status_code == 200, r.text
    assert r.json()["passed"] == 0
    assert r.json()["gated"][0]["gate"]["failed"] == ["Q1", "Q6"]
    detail = client.get(f"/api/hunt-campaigns/{cid}", headers=headers).json()
    finding = detail["findings"][0]
    assert finding["status"] == "gated"
    assert finding["gate_failed"] == ["Q1", "Q6"]
    # A chain over a gated link is rejected at the gate (not just
    # at validation): the gated link is validated but on the
    # never-submit list, so it fails Q7 at triage.
    gated_link = client.post(f"/api/hunt-campaigns/{cid}/findings", json={
        "title": "injection-eval in app.py", "rule": "injection-eval",
        "file": "app.py", "line": 4, "severity": "high",
        "evidence": "eval(x)", "validation_status": "validated",
        "never_submit_class": "self-xss"},
        headers=headers).json()
    other = client.post(f"/api/hunt-campaigns/{cid}/findings", json={
        "title": "injection-sql in other.py", "rule": "injection-sql",
        "file": "other.py", "line": 7, "severity": "high",
        "evidence": "q = f\"SELECT\"", "validation_status": "validated"},
        headers=headers).json()
    r = client.post(f"/api/hunt-campaigns/{cid}/triage", headers=headers)
    assert r.status_code == 200, r.text
    detail = client.get(f"/api/hunt-campaigns/{cid}", headers=headers).json()
    by_id = {f["id"]: f for f in detail["findings"]}
    assert by_id[gated_link["id"]]["gate_failed"] == ["Q7"]
    assert by_id[other["id"]]["gate_status"] == "reportable"
    r = client.post(f"/api/hunt-campaigns/{cid}/chains",
                    json={"links": [gated_link["id"], other["id"]]},
                    headers=headers)
    assert r.status_code == 422
    assert "did not pass the gate" in r.text


def test_api_render_check_and_dry_run_gate(env):
    client = env["client"]
    headers = _auth_headers(client)
    data = _create_campaign(client, headers)
    cid = data["id"]
    _advance(client, headers, cid, "sync", {"endpoints": [
        {"kind": "file", "identifier": "mainfiles/backend/api.py"}]})

    # Render check needs a canonical report first.
    r = client.post(f"/api/hunt-campaigns/{cid}/render-check",
                    json={"format": "json", "rendered": "{}"},
                    headers=headers)
    assert r.status_code == 422
    r = client.post(f"/api/hunt-campaigns/{cid}/report",
                    json={"format": "json"}, headers=headers)
    assert r.status_code == 200, r.text
    rendered = r.json()["rendered"]
    r = client.post(f"/api/hunt-campaigns/{cid}/render-check",
                    json={"format": "json", "rendered": rendered},
                    headers=headers)
    assert r.status_code == 200
    assert r.json()["matches"] is True
    tampered = json.loads(rendered)
    tampered["name"] = "someone else"
    r = client.post(f"/api/hunt-campaigns/{cid}/render-check",
                    json={"format": "json",
                          "rendered": json.dumps(tampered)},
                    headers=headers)
    assert r.json()["matches"] is False
    assert "name" in r.json()["diverging_fields"]

    # Dry-run plan: creating it changes nothing.
    before = client.get(f"/api/hunt-campaigns/{cid}", headers=headers).json()
    r = client.post(f"/api/hunt-campaigns/{cid}/dry-run-plans",
                    json={"operations": ["clear_brain"]}, headers=headers)
    assert r.status_code == 201, r.text
    plan = r.json()
    assert plan["changes_nothing"] is True
    assert plan["plan"][0]["op"] == "clear_brain"
    after = client.get(f"/api/hunt-campaigns/{cid}", headers=headers).json()
    assert after["brain"] == before["brain"]
    # Execution without confirmation is refused...
    r = client.post(
        f"/api/hunt-campaigns/{cid}/dry-run-plans/{plan['plan_id']}/execute",
        json={"execute": False}, headers=headers)
    assert r.status_code == 422
    after = client.get(f"/api/hunt-campaigns/{cid}", headers=headers).json()
    assert len(after["brain"]) == 1
    # ...with confirmation it executes exactly the plan's operations.
    r = client.post(
        f"/api/hunt-campaigns/{cid}/dry-run-plans/{plan['plan_id']}/execute",
        json={"execute": True}, headers=headers)
    assert r.status_code == 200, r.text
    assert r.json()["executed_operations"] == ["clear_brain"]
    after = client.get(f"/api/hunt-campaigns/{cid}", headers=headers).json()
    assert after["brain"] == []
    # A plan runs once; an unknown operation never becomes a plan.
    r = client.post(
        f"/api/hunt-campaigns/{cid}/dry-run-plans/{plan['plan_id']}/execute",
        json={"execute": True}, headers=headers)
    assert r.status_code == 422
    r = client.post(f"/api/hunt-campaigns/{cid}/dry-run-plans",
                    json={"operations": ["wipe_everything"]}, headers=headers)
    assert r.status_code == 422


def test_api_rag_recall_route_reports_none_on_empty_collection(env):
    client = env["client"]
    headers = _auth_headers(client)
    r = client.post("/api/memory/recall-with-mode",
                    json={"query": "quasiflobber", "top_k": 3},
                    headers=headers)
    assert r.status_code == 200, r.text
    assert r.json() == {"query": "quasiflobber", "retrieval_mode": "none",
                        "records": []}


def test_hunt_campaign_team_template_uses_existing_slugs():
    template = agent_templates.get_team_template("hunt-campaign")
    assert template is not None
    assert template.slug == "hunt-campaign"
    # team_template_to_dict indexes the agent catalogue: a missing
    # slug raises, so this proves every member slug exists.
    as_dict = agent_templates.team_template_to_dict(template)
    assert [m["slug"] for m in as_dict["members"]] == list(template.members)
    assert len(agent_templates.TEAM_TEMPLATES) == 6
