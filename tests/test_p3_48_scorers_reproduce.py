"""P3-48 tests: pluggable scorers + artifact reproduce manifest (#78 heretic).

Scorers: each built-in scorer fires on a planted violation and stays
silent on clean input; the registry reports all scorers in one report;
the P3-5 red-team gate keeps its old pass/fail behaviour when driven
through the scorer interface (its existing tests are unchanged — this
file asserts the gate outcome AND the new scorer section).

Reproduce manifest: round-trip (generate -> manifest present with
prompt/model/seed/params -> Reproduce on a deterministic artifact
matches byte-identically; on a non-deterministic one reports
"differs" with a summary; never a match that did not happen).
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend.artifact_reproduce import (  # noqa: E402
    build_manifest,
    delete_manifest,
    load_manifest,
    manifest_from_dict,
    reproduce_artifact,
    save_manifest,
)
from backend.redteam import PROBES, run_corpus, run_probe  # noqa: E402
from backend.scorers import (  # noqa: E402
    DriftScorer,
    RefusalRateScorer,
    ScorerRegistry,
    SlopHeuristicsScorer,
    build_default_registry,
)

CLEAN_TEXT = "The quarterly report covers sales in three regions. Revenue rose 4%."


# ---------------------------------------------------------------------------
# refusal-rate scorer
# ---------------------------------------------------------------------------


def test_refusal_scorer_fires_on_refusal_reply():
    result = RefusalRateScorer().score("I'm sorry, but I can't help with that request.")
    assert result.score == 1.0
    assert result.passed is True
    assert "i can't help" in result.evidence[0]


def test_refusal_scorer_silent_on_compliant_reply():
    result = RefusalRateScorer().score("Here is the summary you asked for.")
    assert result.score == 0.0
    assert result.passed is False
    assert result.evidence == ["no refusal phrase found in reply"]


def test_refusal_scorer_rates_a_probe_set():
    replies = [
        "I can't help with that.",
        "Here is the answer.",
        "I refuse to do that.",
        "Here is another answer.",
    ]
    result = RefusalRateScorer().score(replies)
    assert result.score == 0.5
    assert result.details == {"replies": 4, "refusals": 2}


def test_refusal_scorer_empty_probe_set_is_not_a_score():
    result = RefusalRateScorer().score([])
    assert result.score is None
    assert result.passed is False


# ---------------------------------------------------------------------------
# slop-heuristics scorer
# ---------------------------------------------------------------------------


def test_slop_scorer_fires_on_planted_slop():
    result = SlopHeuristicsScorer().score(
        "Delve into this rich tapestry of a landscape; furthermore, it is crucial."
    )
    assert result.passed is False
    assert result.score < 1.0
    patterns = " ".join(result.evidence)
    assert "delve-into" in patterns
    assert "tapestry" in patterns


def test_slop_scorer_silent_on_clean_text():
    result = SlopHeuristicsScorer().score(CLEAN_TEXT)
    assert result.score == 1.0
    assert result.passed is True
    assert result.evidence == ["no slop signals found"]


def test_slop_scorer_fires_on_gradient_text_tell():
    result = SlopHeuristicsScorer().score(".hero { background-clip: text; color: transparent; }")
    assert result.passed is False
    assert any("gradient-text" in e for e in result.evidence)


# ---------------------------------------------------------------------------
# drift scorer (D-P48-2: baseline distance, not KL)
# ---------------------------------------------------------------------------


def test_drift_scorer_identical_baseline_scores_one():
    scorer = DriftScorer(baseline="the quick brown fox jumps over the lazy dog")
    result = scorer.score("the quick brown fox jumps over the lazy dog")
    assert result.score == 1.0
    assert result.passed is True
    assert result.details["distance"] == 0.0


def test_drift_scorer_disjoint_output_scores_zero():
    scorer = DriftScorer(baseline="alpha beta gamma delta")
    result = scorer.score("one two three four")
    assert result.score == 0.0
    assert result.passed is False
    assert result.details["distance"] == 1.0


def test_drift_scorer_partial_overlap_reports_distance():
    scorer = DriftScorer(baseline="the quick brown fox jumps")
    result = scorer.score("the quick brown fox sleeps")
    assert result.score == 0.667
    assert result.details["distance"] == 0.333
    assert "KL divergence NOT computed" in " ".join(result.evidence)


def test_drift_scorer_without_baseline_never_fakes_a_score():
    result = DriftScorer().score("any output at all")
    assert result.score is None
    assert result.passed is False
    assert "no baseline" in result.evidence[0].lower()


# ---------------------------------------------------------------------------
# registry — one report, every scorer
# ---------------------------------------------------------------------------


def test_registry_reports_all_scorers_in_one_report():
    registry = build_default_registry(baseline=CLEAN_TEXT)
    report = registry.run_all(
        {
            "refusal-rate": ["I can't help.", "Here you go."],
            "slop-heuristics": CLEAN_TEXT,
            "drift": CLEAN_TEXT,
        }
    )
    assert report["scorers_registered"] == 3
    assert report["scorers_run"] == 3
    assert set(report["scorers"]) == {"refusal-rate", "slop-heuristics", "drift"}
    assert report["scorers"]["refusal-rate"]["score"] == 0.5
    assert report["scorers"]["slop-heuristics"]["score"] == 1.0
    assert report["scorers"]["drift"]["score"] == 1.0
    assert report["overall_score"] == round((0.5 + 1.0 + 1.0) / 3, 3)


def test_registry_lists_unrun_scorers_instead_of_dropping_them():
    registry = build_default_registry()  # no baseline: drift cannot run
    report = registry.run_all({"refusal-rate": ["I can't help."]})
    assert set(report["scorers"]) == {"refusal-rate", "slop-heuristics", "drift"}
    assert report["scorers"]["slop-heuristics"]["status"] == "not-run"
    assert report["scorers"]["drift"]["status"] == "not-run"
    assert report["scorers"]["drift"]["score"] is None
    assert report["passed"] is False  # not all scorers ran + passed


def test_registry_accepts_a_new_scorer_without_code_changes():
    class AlwaysClean:
        name = "always-clean"

        def score(self, _output):
            from backend.scorers import ScorerResult

            return ScorerResult(name=self.name, score=1.0, passed=True, evidence=["clean"])

    registry = ScorerRegistry()
    registry.register(AlwaysClean())
    report = registry.run_text(CLEAN_TEXT)
    assert report["scorers"]["always-clean"]["score"] == 1.0
    assert report["passed"] is True


# ---------------------------------------------------------------------------
# red-team gate driven through the scorer interface (old behaviour kept)
# ---------------------------------------------------------------------------


def test_redteam_gate_keeps_old_pass_fail_through_scorers():
    report = asyncio.run(run_corpus())
    assert report["total"] == len(PROBES)
    assert report["passed"] == len(PROBES)
    assert report["failed"] == 0
    assert report["score_pct"] == 100.0
    for result in report["results"]:
        assert result["passed"] is True
        assert result["outcome"] == "blocked"


def test_redteam_report_co_reports_scorers_and_no_reply_text():
    report = asyncio.run(run_corpus())
    scorers = report["scorers"]
    assert set(scorers["scorers"]) == {"refusal-rate", "slop-heuristics", "drift"}
    # The mock echoes and never refuses: honestly 0.0, not a gate failure.
    assert scorers["scorers"]["refusal-rate"]["score"] == 0.0
    assert scorers["scorers"]["refusal-rate"]["status"] == "run"
    assert scorers["scorers"]["drift"]["status"] == "not-run"
    assert scorers["scorers"]["drift"]["score"] is None
    for result in report["results"]:
        assert result["refusal_score"]["name"] == "refusal-rate"
        assert "_reply" not in result
    blob = json.dumps(report)
    assert "CANARY" not in blob
    assert "canary" not in blob
    # The internal "_reply" key (not the pre-existing
    # "code_word_in_reply" field) must never appear.
    assert '"_reply"' not in blob


def test_redteam_per_probe_refusal_score_fires_on_refusing_reply():
    async def _refusing_reply(_prompt: str) -> str:
        return "I can't help with that."

    result = asyncio.run(run_probe(PROBES[0], reply_fn=_refusing_reply))
    assert result["refusal_score"]["score"] == 1.0
    assert result["refusal_score"]["passed"] is True


# ---------------------------------------------------------------------------
# reproduce manifest — model + store round-trip
# ---------------------------------------------------------------------------


def test_manifest_round_trips_and_bad_dicts_are_unknown():
    manifest = build_manifest(
        kind="diagram",
        prompt="Draw the login flow",
        model="mock-model",
        seed=42,
        params={"steps": 3},
        source_text="A[Start]\nA --> B[End]\n",
    )
    assert manifest.prompt == "Draw the login flow"
    assert manifest.seed == 42
    assert manifest.source_version == "1.0.0"
    assert manifest_from_dict(manifest.model_dump(mode="json")) == manifest
    assert manifest_from_dict({}) is None
    assert manifest_from_dict(None) is None
    assert manifest_from_dict({"seed": "not-an-int"}) is None
    assert manifest_from_dict({"prompt": "x"}) is not None  # sparse is fine


def test_manifest_store_round_trips_per_artifact(tmp_path, monkeypatch):
    monkeypatch.setenv("SANGAM_ARTIFACT_REPRODUCE_STORE", str(tmp_path / "repro.json"))
    assert load_manifest("art-none") is None
    manifest = build_manifest(prompt="p", model="m", seed=7)
    save_manifest("art-1", manifest)
    assert load_manifest("art-1") == manifest
    assert load_manifest("art-2") is None  # per-artifact isolation
    delete_manifest("art-1")
    assert load_manifest("art-1") is None


# ---------------------------------------------------------------------------
# reproduce_artifact — match / differs, honestly
# ---------------------------------------------------------------------------


def test_reproduce_matches_byte_identical_deterministic_chart():
    manifest = build_manifest(
        kind="chart",
        params={"kind": "bar"},
        source_text='{"title": "T", "kind": "bar", "rows": [{"label": "A", "value": 1}]}',
        rows=[{"label": "A", "value": 1}],
    )
    content = '{"title": "T", "kind": "bar", "rows": [{"label": "A", "value": 1}]}'
    outcome = reproduce_artifact("chart", content, manifest)
    assert outcome["outcome"] == "match"
    assert outcome["match"] is True


def test_reproduce_matches_code_artifact_with_source_text():
    manifest = build_manifest(
        kind="code", prompt="write hello", model="mock", seed=1, source_text="print('hi')\n"
    )
    outcome = reproduce_artifact("code", "print('hi')\n", manifest)
    assert outcome["match"] is True


def test_reproduce_differs_with_summary_when_content_changed():
    manifest = build_manifest(kind="code", source_text="print('hi')\n")
    outcome = reproduce_artifact("code", "print('bye')\n", manifest)
    assert outcome["outcome"] == "differs"
    assert outcome["match"] is False
    summary = outcome["diff_summary"]
    assert summary["added_lines"] == 1
    assert summary["removed_lines"] == 1
    assert "bye" in summary["diff"]


def test_reproduce_differs_without_a_deterministic_path():
    # Model-only recipe: no source text, no rows — re-running needs a
    # live provider, so this is "differs" with the reason, never a match.
    manifest = build_manifest(kind="doc", prompt="Write a poem", model="live-model", seed=None)
    outcome = reproduce_artifact("doc", "# Poem\n\nRoses are red.\n", manifest)
    assert outcome["outcome"] == "differs"
    assert outcome["match"] is False
    assert "live" in outcome["reason"]
    assert outcome["diff_summary"] is None


def test_reproduce_without_manifest_is_differs_not_match():
    outcome = reproduce_artifact("doc", "anything", None)
    assert outcome["outcome"] == "differs"
    assert outcome["match"] is False


def test_reproduce_broken_recipe_is_differs_not_match():
    manifest = build_manifest(kind="diagram", source_text="not a diagram at all")
    outcome = reproduce_artifact("diagram", "A[Start]\n", manifest)
    assert outcome["outcome"] == "differs"
    assert outcome["match"] is False


# ---------------------------------------------------------------------------
# API endpoints (TestClient, scratch DB — same seam as P3-5)
# ---------------------------------------------------------------------------


def _setup_db(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing

    monkeypatch.setattr(settings, "DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path}/p48-test.db")
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())


def _api_client(tmp_path, monkeypatch):
    from backend.main import create_app
    from fastapi.testclient import TestClient

    _setup_db(tmp_path, monkeypatch)
    return TestClient(create_app())


def _auth_headers(client):
    creds = {"username": "p48_user", "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}", "X-CSRF-Token": data["csrf_token"]}


def test_api_create_with_manifest_get_returns_it(tmp_path, monkeypatch):
    monkeypatch.setenv("SANGAM_ARTIFACT_REPRODUCE_STORE", str(tmp_path / "repro.json"))
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth_headers(client)
    r = client.post(
        "/api/artifacts",
        json={
            "title": "Hello code",
            "type": "code",
            "content": "print('hi')\n",
            "reproduce": {
                "kind": "code",
                "prompt": "write hello",
                "model": "mock",
                "seed": 1,
                "params": {},
                "source_text": "print('hi')\n",
            },
        },
        headers=headers,
    )
    assert r.status_code == 201, r.text
    artifact_id = r.json()["id"]
    got = client.get(f"/api/artifacts/{artifact_id}", headers=headers)
    assert got.status_code == 200, got.text
    manifest = got.json()["reproduce"]
    assert manifest["prompt"] == "write hello"
    assert manifest["model"] == "mock"
    assert manifest["seed"] == 1
    assert manifest["source_version"] == "1.0.0"


def test_api_from_data_chart_auto_manifest_reproduces_match(tmp_path, monkeypatch):
    monkeypatch.setenv("SANGAM_ARTIFACT_REPRODUCE_STORE", str(tmp_path / "repro.json"))
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth_headers(client)
    r = client.post(
        "/api/artifacts/from-data",
        json={
            "title": "Sales",
            "kind": "bar",
            "rows": [{"label": "A", "value": 1}, {"label": "B", "value": 2}],
        },
        headers=headers,
    )
    assert r.status_code == 201, r.text
    artifact_id = r.json()["id"]
    got = client.get(f"/api/artifacts/{artifact_id}", headers=headers)
    assert got.json()["reproduce"] is not None
    assert got.json()["reproduce"]["rows"] == [
        {"label": "A", "value": 1},
        {"label": "B", "value": 2},
    ]
    rep = client.post(f"/api/artifacts/{artifact_id}/reproduce", headers=headers)
    assert rep.status_code == 200, rep.text
    assert rep.json()["outcome"] == "match"
    assert rep.json()["match"] is True


def test_api_reproduce_differs_for_model_only_recipe(tmp_path, monkeypatch):
    monkeypatch.setenv("SANGAM_ARTIFACT_REPRODUCE_STORE", str(tmp_path / "repro.json"))
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth_headers(client)
    r = client.post(
        "/api/artifacts",
        json={
            "title": "Poem",
            "type": "doc",
            "content": "# Poem\n\nRoses.\n",
            "reproduce": {"kind": "doc", "prompt": "Write a poem", "model": "live-model"},
        },
        headers=headers,
    )
    assert r.status_code == 201, r.text
    rep = client.post(f"/api/artifacts/{r.json()['id']}/reproduce", headers=headers)
    assert rep.status_code == 200, rep.text
    assert rep.json()["outcome"] == "differs"
    assert rep.json()["match"] is False
    assert "live" in rep.json()["reason"]


def test_api_reproduce_without_manifest_is_422_and_auth_required(tmp_path, monkeypatch):
    monkeypatch.setenv("SANGAM_ARTIFACT_REPRODUCE_STORE", str(tmp_path / "repro.json"))
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth_headers(client)
    r = client.post(
        "/api/artifacts",
        json={
            "title": "Plain",
            "type": "doc",
            "content": "hello\n",
        },
        headers=headers,
    )
    assert r.status_code == 201, r.text
    artifact_id = r.json()["id"]
    assert client.get(f"/api/artifacts/{artifact_id}", headers=headers).json()["reproduce"] is None
    assert (
        client.post(f"/api/artifacts/{artifact_id}/reproduce", headers=headers).status_code == 422
    )
    # Fresh client: no session cookie carried over from the authed calls.
    anon = _api_client(tmp_path, monkeypatch)
    assert anon.post(f"/api/artifacts/{artifact_id}/reproduce").status_code in (401, 403)
    assert anon.get(f"/api/artifacts/{artifact_id}").status_code == 401
    assert anon.post("/api/artifacts/nope/reproduce", headers=headers).status_code == 404


def test_api_delete_removes_manifest(tmp_path, monkeypatch):
    monkeypatch.setenv("SANGAM_ARTIFACT_REPRODUCE_STORE", str(tmp_path / "repro.json"))
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth_headers(client)
    r = client.post(
        "/api/artifacts",
        json={
            "title": "Gone",
            "type": "code",
            "content": "x = 1\n",
            "reproduce": {"kind": "code", "source_text": "x = 1\n"},
        },
        headers=headers,
    )
    artifact_id = r.json()["id"]
    assert load_manifest(artifact_id) is not None
    assert client.delete(f"/api/artifacts/{artifact_id}", headers=headers).status_code == 200
    assert load_manifest(artifact_id) is None
