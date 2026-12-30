"""P8-EVAL-2: temperature fitting, skill CI gate, corpus import shape,
visual fixture benchmark, template gallery, trained-model registry.

No live model, training, or external benchmark claim anywhere here.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import pytest
from httpx import ASGITransport, AsyncClient

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend.config import settings  # noqa: E402
from backend.database import Base, get_engine, reset_engine_for_testing  # noqa: E402
from backend.eval_depth import (  # noqa: E402
    fit_temperature,
    image_templates,
    parse_external_corpus,
    skill_ci_gate,
    visual_benchmark,
)
from backend.main import create_app  # noqa: E402


@pytest.fixture
async def client(tmp_path):
    settings.DATABASE_URL = f"sqlite+aiosqlite:///{tmp_path}/eval2.db"
    reset_engine_for_testing()
    engine = get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    app = create_app()
    async with AsyncClient(transport=ASGITransport(app=app),
                           base_url="http://test") as ac:
        resp = await ac.post("/api/auth/register", json={
            "username": "tester", "password": "Password123"})
        assert resp.status_code == 201, resp.text
        csrf = ac.cookies.get("sangam_csrf")
        if csrf:
            ac.headers["X-CSRF-Token"] = csrf
        yield ac
    await engine.dispose()


# ------------------------------------------------------------- pure units

def test_temperature_fitting_softens_overconfidence():
    # 90% confident but only ~60% correct -> T > 1, NLL/ECE improve.
    samples = ([{"confidence": 0.9, "correct": True}] * 12
               + [{"confidence": 0.9, "correct": False}] * 8
               + [{"confidence": 0.6, "correct": True}] * 6
               + [{"confidence": 0.6, "correct": False}] * 4)
    report = fit_temperature(samples)
    assert report["temperature"] > 1
    assert report["after"]["nll"] < report["before"]["nll"]
    assert report["after"]["ece"] <= report["before"]["ece"]
    assert report["samples"] == 30


def test_temperature_fitting_refuses_no_evidence():
    with pytest.raises(ValueError):
        fit_temperature([{"confidence": 0.9, "correct": True}] * 3)
    with pytest.raises(ValueError):  # one-sided labels
        fit_temperature([{"confidence": 0.9, "correct": True}] * 10)
    with pytest.raises(ValueError):
        fit_temperature([{"confidence": 2, "correct": True}] * 10)


def test_skill_gate_blocked_without_suite_and_pass_with_evidence():
    skill = {"id": "demo", "description": "d", "prompt_template": "body",
             "allowed_tools": ["web_search"]}
    blocked = skill_ci_gate(skill, security_findings=[],
                            runtime_tools={"web_search"}, suite=None)
    assert blocked["verdict"] == "blocked"
    assert "skill_ci_gate.py" in blocked["ci_workflow"]
    passed = skill_ci_gate(
        skill, security_findings=[], runtime_tools={"web_search"},
        suite={"approved": True, "case_count": 5, "latest_pass_rate": 0.9})
    assert passed["verdict"] == "pass"
    failed = skill_ci_gate(
        skill, security_findings=[{"severity": "high"}],
        runtime_tools={"web_search"},
        suite={"approved": True, "case_count": 5, "latest_pass_rate": 0.9})
    assert failed["verdict"] == "fail"


def test_corpus_parsers_all_formats():
    lme = parse_external_corpus("longmemeval", json.dumps([{
        "question": "What city?", "answer": "Paris",
        "question_type": "single-session",
        "haystack_sessions": [[{"role": "user", "content": "I live in Paris"}]],
    }, {"question": "broken"}]))
    assert len(lme["cases"]) == 1 and lme["skipped"] == 1
    assert "Paris" in lme["cases"][0]["prompt"]
    assert lme["cases"][0]["source"] == "corpus:longmemeval"
    locomo = parse_external_corpus("locomo", json.dumps([{
        "conversation": {"session_1": [{"speaker": "A", "text": "My dog is Rex"}]},
        "qa": [{"question": "Dog name?", "answer": "Rex", "category": 1}],
    }]))
    assert len(locomo["cases"]) == 1
    assert "Rex" in locomo["cases"][0]["prompt"]
    generic = parse_external_corpus(
        "generic", '{"prompt": "Say hi", "expected": "hi"}\nnot json\n')
    assert len(generic["cases"]) == 1 and generic["skipped"] == 1
    with pytest.raises(ValueError):
        parse_external_corpus("longmemeval", "[]")


def test_visual_benchmark_fixtures():
    report = visual_benchmark(k=3)
    assert report["summary"]["combined"]["recall_at_3"] >= \
        report["summary"]["text"]["recall_at_3"]
    assert report["summary"]["visual"]["recall_at_3"] > 0
    assert "Fixture" in report["note"]


def test_template_gallery_generated_previews_no_assets():
    gallery = image_templates()
    assert gallery["total"] >= 24
    for tpl in gallery["templates"]:
        assert tpl["preview"]["kind"] == "generated-svg"
        assert tpl["attribution"] == "Sangam original template"
        assert "{subject}" in tpl["prompt"]
    assert image_templates(category="Food")["templates"]
    assert all(t["category"] == "Food"
               for t in image_templates(category="Food")["templates"])


def test_skill_ci_gate_cli_exit_codes(tmp_path):
    if not (_ROOT / "scripts" / "skill_ci_gate.py").exists():
        pytest.skip("isolated runner does not copy scripts/")
    manifest = {
        "skill": {"id": "demo", "description": "d",
                  "prompt_template": "body", "allowed_tools": []},
        "security_findings": [], "runtime_tools": [],
        "suite": {"approved": True, "case_count": 3,
                  "latest_pass_rate": 1.0},
    }
    path = tmp_path / "gate.json"
    path.write_text(json.dumps(manifest), encoding="utf-8")
    ok = subprocess.run(
        [sys.executable, str(_ROOT / "scripts" / "skill_ci_gate.py"),
         "--manifest", str(path)], check=False, capture_output=True, text=True)
    assert ok.returncode == 0, ok.stderr
    manifest["suite"] = None
    path.write_text(json.dumps(manifest), encoding="utf-8")
    blocked = subprocess.run(
        [sys.executable, str(_ROOT / "scripts" / "skill_ci_gate.py"),
         "--manifest", str(path)], check=False, capture_output=True, text=True)
    assert blocked.returncode == 1
    assert json.loads(blocked.stdout)["verdict"] == "blocked"


# ------------------------------------------------------------------- API

async def test_corpus_import_creates_unapproved_suite(client):
    resp = await client.post("/api/eval-depth/corpus/import", json={
        "format": "generic", "name": "Mine",
        "content": '{"prompt": "Say ready", "expected": "ready"}'})
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["suite"]["approved"] is False
    assert body["imported"] == 1
    detail = await client.get(f"/api/eval-suites/{body['suite']['id']}")
    assert detail.status_code == 200
    assert detail.json()["cases"][0]["source"] == "corpus:generic"
    bad = await client.post("/api/eval-depth/corpus/import", json={
        "format": "generic", "content": "[]"})
    assert bad.status_code == 422


async def test_temperature_fit_endpoint_labels_and_samples(client):
    suite = (await client.post("/api/eval-suites",
                               json={"name": "Cal"})).json()["suite"]
    # No labels yet -> honest 422.
    resp = await client.post(
        f"/api/eval-suites/{suite['id']}/temperature-fit", json={})
    assert resp.status_code == 422
    samples = ([{"confidence": 0.9, "correct": True}] * 6
               + [{"confidence": 0.9, "correct": False}] * 4)
    resp = await client.post(
        f"/api/eval-suites/{suite['id']}/temperature-fit",
        json={"samples": samples})
    assert resp.status_code == 200, resp.text
    assert resp.json()["temperature"] > 1
    missing = await client.post(
        "/api/eval-suites/nope00000000/temperature-fit", json={})
    assert missing.status_code == 404


async def test_skill_gate_endpoint_real_skill_blocked(client):
    resp = await client.post("/api/eval-depth/skill-gate",
                             json={"skill_id": "web-search"})
    assert resp.status_code == 200, resp.text
    assert resp.json()["verdict"] in ("blocked", "fail")  # no suite linked
    checks = {c["check"]: c["status"] for c in resp.json()["checks"]}
    assert checks["eval_suite"] == "blocked"
    missing = await client.post("/api/eval-depth/skill-gate",
                                json={"skill_id": "no-such-skill"})
    assert missing.status_code == 404


async def test_visual_and_templates_endpoints(client):
    resp = await client.post("/api/eval-depth/visual-benchmark", json={"k": 3})
    assert resp.status_code == 200, resp.text
    assert resp.json()["summary"]["combined"]["mrr"] > 0
    resp = await client.get("/api/eval-depth/image-templates?category=Food")
    assert resp.status_code == 200
    tpl = resp.json()["templates"][0]
    resp = await client.post(
        f"/api/eval-depth/image-templates/{tpl['id']}/render",
        json={"subject": "ramen"})
    assert "ramen" in resp.json()["prompt"]


async def test_trained_model_registry_lifecycle(client):
    train = await client.post("/api/eval-depth/trained-models/train", json={})
    assert train.status_code == 422
    assert "does not run GPU training" in train.json()["detail"]
    ids = []
    for version in ("1", "2"):
        resp = await client.post("/api/eval-depth/trained-models", json={
            "name": "my-character", "kind": "character",
            "base_model": "base-xl", "artifact_ref": f"chars/v{version}",
            "version": version, "serving_model_id": f"local/char-v{version}"})
        assert resp.status_code == 201, resp.text
        ids.append(resp.json()["model"]["id"])
    resp = await client.post(
        f"/api/eval-depth/trained-models/{ids[1]}/activate", json={})
    assert resp.json()["model"]["status"] == "active"
    serving = (await client.get("/api/eval-depth/serving")).json()
    assert [t["version"] for t in serving["trained"]] == ["2"]
    # Rollback = activate the older version.
    resp = await client.post(
        f"/api/eval-depth/trained-models/{ids[0]}/activate", json={})
    assert resp.json()["model"]["status"] == "active"
    models = (await client.get("/api/eval-depth/trained-models")).json()["models"]
    by_version = {m["version"]: m["status"] for m in models}
    assert by_version == {"1": "active", "2": "retired"}
    bad = await client.post("/api/eval-depth/trained-models", json={
        "name": "x", "kind": "magic"})
    assert bad.status_code == 422
    deleted = await client.delete(f"/api/eval-depth/trained-models/{ids[1]}")
    assert deleted.status_code == 200
    gone = await client.patch(f"/api/eval-depth/trained-models/{ids[1]}",
                              json={"status": "active"})
    assert gone.status_code == 404
