"""Phase F P3-76 — deep-extraction second passes (5 picks + runners-up).

Pure-unit coverage for the new mechanisms plus API-level checks for
watched-source kinds/stale, App Mode, partial re-execution, local
serve adapters, interactive specs, teaching profile and the WS
fan-out. Live providers are never required: model seams are stubbed
at the same boundary existing tests stub.
"""
from __future__ import annotations

import asyncio
import os
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

os.environ["TEST_MODE"] = "1"

import pytest
from fastapi.testclient import TestClient

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend import kb_sync  # noqa: E402
from backend.config import settings  # noqa: E402
from backend.database import Base, get_engine, reset_engine_for_testing  # noqa: E402
from backend.main import create_app  # noqa: E402

USER = "p376_user"


# ---------------------------------------------------------------- Pick 1
def test_source_kind_validation_and_bucket_refusal(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    assert kb_sync.validate_source_kind("folder", root) == "folder"
    assert kb_sync.validate_source_kind("wiki", root) == "wiki"
    with pytest.raises(kb_sync.WatchedFolderError, match="git repository"):
        kb_sync.validate_source_kind("git", root)
    (root / ".git").mkdir()
    assert kb_sync.validate_source_kind("git", root) == "git"
    with pytest.raises(kb_sync.WatchedFolderError, match="no live bucket"):
        kb_sync.validate_source_kind("bucket", root)
    with pytest.raises(kb_sync.WatchedFolderError, match="Unknown"):
        kb_sync.validate_source_kind("sftp", root)


def test_git_head_ref_and_wiki_scan_and_poll_interval(tmp_path):
    root = tmp_path / "repo"
    (root / ".git" / "refs" / "heads").mkdir(parents=True)
    (root / ".git" / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")
    (root / ".git" / "refs" / "heads" / "main").write_text("a" * 40 + "\n", encoding="utf-8")
    assert kb_sync.git_head_ref(root) == "main@aaaaaaaaaaaa"
    (root / "page.md").write_text("# Page", encoding="utf-8")
    (root / "data.csv").write_text("a,b", encoding="utf-8")
    wiki = kb_sync.scan_folder(root, kb_sync.WIKI_EXTENSIONS)
    assert [f.rel_path for f in wiki.files] == ["page.md"]
    assert kb_sync.validate_poll_interval(0) == 0
    assert kb_sync.validate_poll_interval(15) == 15
    with pytest.raises(kb_sync.WatchedFolderError):
        kb_sync.validate_poll_interval(2)


def test_poll_due_opt_in_only():
    now = datetime.now(UTC)
    base = {"enabled": True, "poll_interval_minutes": 15,
            "last_checked_at": now - timedelta(minutes=20),
            "last_synced_at": None, "created_at": now - timedelta(days=1)}
    assert kb_sync.poll_due(SimpleNamespace(**base), now) is True
    assert kb_sync.poll_due(SimpleNamespace(
        **{**base, "poll_interval_minutes": 0}), now) is False
    assert kb_sync.poll_due(SimpleNamespace(
        **{**base, "enabled": False}), now) is False
    assert kb_sync.poll_due(SimpleNamespace(
        **{**base, "last_checked_at": now}), now) is False


# ---------------------------------------------------------------- Pick 2
def test_blind_routing_bounded_adjustment():
    from backend.model_routing import blind_adjustment, select_model

    assert blind_adjustment(0, 0) == 0.0
    assert 0 < blind_adjustment(1, 0) <= 0.05  # shrinkage: one vote is small
    assert blind_adjustment(50, 0) <= 0.15
    assert blind_adjustment(0, 50) >= -0.15
    candidates = [
        {"id": "fast", "context_window": 8000},
        {"id": "liked", "context_window": 8000},
    ]
    stats = {"fast": {"avg_duration_ms": 100, "runs": 5},
             "liked": {"avg_duration_ms": 110, "runs": 5}}
    plain = select_model(candidates, stats)
    assert plain["model_id"] == "fast"
    routed = select_model(candidates, stats, blind_preferences={
        "liked": {"weighted_wins": 20, "weighted_losses": 0, "votes": 20}})
    # 110ms discounted by ~13% beats 100ms; adjustment is auditable.
    assert routed["model_id"] == "liked"
    liked = next(s for s in routed["scores"] if s["model"] == "liked")
    assert liked["blind_votes"] == 20 and liked["blind_adjustment"] > 0.1
    assert "Blind preference applied" in routed["reason"]
    # A proven loser never wins on blind alone against a much faster model.
    routed2 = select_model(candidates, {
        "fast": {"avg_duration_ms": 50, "runs": 5},
        "liked": {"avg_duration_ms": 110, "runs": 5}},
        blind_preferences={"liked": {"weighted_wins": 20,
                                     "weighted_losses": 0, "votes": 20}})
    assert routed2["model_id"] == "fast"


# ---------------------------------------------------------------- Pick 3
def test_audio_and_image_op_recipes():
    from backend.artifact_recipe import (
        build_audio_recipe,
        build_image_op_recipe,
        recipe_from_dict,
    )

    audio = build_audio_recipe("Hello world", voice="aria", engine="tts")
    assert audio.kind == "audio" and audio.prompt == "Hello world"
    assert audio.parameters["voice"] == "aria"
    op1 = build_image_op_recipe("upscale", method="local",
                                arguments={"factor": 2.0}, source_sha256="abc")
    op2 = build_image_op_recipe("edit", method="local", previous=op1)
    ops = [step["op"] for step in op2.parameters["operations"]]
    assert ops == ["upscale", "edit"]
    assert op2.prompt is None and op2.model is None  # never invented
    assert recipe_from_dict(op2.model_dump(mode="json")) is not None
    assert ("Operations", "upscale → edit") in op2.display_lines()


def test_app_form_schema_and_partial_plan():
    from backend.workflows import app_form_schema, node_fingerprint, plan_partial_rerun

    definition = {
        "nodes": [
            {"id": "greet", "type": "text",
             "config": {"template": "Hello {{input.name}}"}},
            {"id": "shout", "type": "transform", "config": {"op": "upper"}},
            {"id": "side", "type": "text", "config": {"template": "static"}},
        ],
        "edges": [{"from": "greet", "to": "shout"}],
    }
    schema = app_form_schema(definition, "Greeter")
    assert [i["name"] for i in schema["inputs"]] == ["name"]
    declared = app_form_schema({**definition, "app": {
        "title": "My App",
        "inputs": [{"name": "name", "label": "Your name", "required": True}]}})
    assert declared["title"] == "My App"
    assert declared["inputs"][0]["label"] == "Your name"

    old = {n["id"]: {"status": "succeeded", "fingerprint": node_fingerprint(n)}
           for n in definition["nodes"]}
    plan = plan_partial_rerun(definition, old)
    assert plan["rerun"] == [] and set(plan["reuse"]) == {"greet", "shout", "side"}
    changed = {
        **definition,
        "nodes": [
            {"id": "greet", "type": "text",
             "config": {"template": "Hi {{input.name}}"}},
            definition["nodes"][1], definition["nodes"][2],
        ],
    }
    plan = plan_partial_rerun(changed, old)
    # greet changed -> shout downstream re-runs; side is reused.
    assert plan["rerun"] == ["greet", "shout"] and plan["reuse"] == ["side"]
    legacy = {nid: {"status": "succeeded"} for nid in old}
    plan = plan_partial_rerun(definition, legacy)
    assert plan["fingerprints_missing"] is True
    assert set(plan["rerun"]) == {"greet", "shout", "side"}


# ---------------------------------------------------------------- Pick 4
def test_run_event_hub_owner_scoped():
    from backend.run_events import RunEventHub

    async def run():
        hub = RunEventHub()
        q1 = hub.subscribe("alice")
        q2 = hub.subscribe("bob")
        assert hub.publish("alice", {"type": "run_transition", "run_id": "r1"}) == 1
        event = await asyncio.wait_for(q1.get(), 1)
        assert event["run_id"] == "r1" and "at" in event
        assert q2.empty()
        hub.unsubscribe(q1)
        assert hub.subscriber_count("alice") == 0

    asyncio.run(run())


# ---------------------------------------------------------------- Pick 5
def test_concept_callouts_evidence_based():
    from backend.graph_teaching import concept_callouts

    hits = concept_callouts("backend/auth.py:require_auth_decorator", {})
    assert [h["concept"] for h in hits] == ["decorator"]
    assert concept_callouts("backend/plain.py:compute_total", {}) == []
    hits = concept_callouts("x", {"signature": "async def fetch()"})
    assert "async" in [h["concept"] for h in hits]


def test_interactive_five_types_validated():
    from backend.learn.classroom import LearnError
    from backend.learn.interactive import validate_interactive

    viz = validate_interactive("visualization", {
        "title": "T", "series": [{"label": "a", "value": 3}]})
    assert viz["series"][0]["value"] == 3.0
    game = validate_interactive("game", {
        "title": "G", "rounds": [{"prompt": "?", "choices": ["a", "b"],
                                  "correct": 1}]})
    assert game["rounds"][0]["correct"] == 1
    mm = validate_interactive("mind_map", {
        "title": "M", "nodes": [{"id": "a", "label": "A"},
                                {"id": "b", "label": "B"}],
        "edges": [{"from": "a", "to": "b"}]}, material="source text here")
    assert mm["material_grounded"] is True
    prog = validate_interactive("programming", {
        "title": "P", "instructions": "Print hi",
        "checks": [{"input": "", "expected": "hi"}]})
    assert "does not execute" in prog["note"]
    sim = validate_interactive("simulation", {
        "title": "S", "intro": "i", "start": "s1",
        "steps": [
            {"id": "s1", "text": "t", "choices": [{"label": "go", "next": "s2"}]},
            {"id": "s2", "text": "t", "choices": [{"label": "go", "next": "s3"}]},
            {"id": "s3", "text": "t", "choices": [], "outcome": "done"},
        ]})
    assert sim["type"] == "simulation"
    with pytest.raises(LearnError):
        validate_interactive("game", {"title": "G", "rounds": [
            {"prompt": "?", "choices": ["a"], "correct": 0}]})
    with pytest.raises(LearnError):
        validate_interactive("hologram", {})


def test_teaching_profile_validation():
    from backend.learn.teaching_profile import validate_profile

    assert validate_profile(None)["level"] == "intermediate"
    assert validate_profile({"level": "beginner"})["level"] == "beginner"
    with pytest.raises(ValueError):
        validate_profile({"level": "wizard"})


# ---------------------------------------------------------------- runners
def test_motion_templates_validate():
    from backend.motion_explainer import MOTION_TEMPLATES, validate_scene_code

    ids = [t["id"] for t in MOTION_TEMPLATES]
    assert "sorting-bars" in ids and "tex-equation" in ids
    for template in MOTION_TEMPLATES:
        assert validate_scene_code(template["scene_code"]) == template["scene_class"]


def test_record_cost_estimated_only_with_real_price(monkeypatch):
    from backend.research import pipeline_upgrade as pu

    unknown = pu.record_cost("hello world", "reply", model="nope::not-a-real-model-xyz")
    assert unknown["cost_basis"] == "unknown" and unknown["cost_usd"] is None
    monkeypatch.setattr(
        "backend.providers.pricing.model_prices",
        lambda _id: (0.000001, 0.000002))
    estimated = pu.record_cost("hello world", "reply text here",
                               model="openai::gpt-test")
    assert estimated["cost_basis"] == "estimated"
    assert estimated["cost_usd"] > 0
    assert "Estimated" in estimated["note"]
    reported = pu.record_cost("a", "b", model="openai::gpt-test",
                              provider_cost_usd=0.5)
    assert reported["cost_basis"] == "reported" and reported["cost_usd"] == 0.5


def test_searxng_unconfigured_is_honest(monkeypatch):
    from backend import websearch

    monkeypatch.setattr(settings, "SEARXNG_BASE_URL", None)
    with pytest.raises(RuntimeError, match="Web search is not set up"):
        asyncio.run(websearch.web_search("x", provider="searxng"))
    with pytest.raises(RuntimeError, match="not set up"):
        asyncio.run(websearch.web_search("x", provider="duckduckgo",
                                         category="images"))


# ---------------------------------------------------------------- API level
@pytest.fixture
def client(tmp_path, monkeypatch):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    monkeypatch.setattr(settings, "WORKSPACE_ROOT", workspace)
    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/test.db")
    monkeypatch.setattr(settings, "UPLOAD_DIR", tmp_path / "uploads")
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    test_client = TestClient(create_app())
    creds = {"username": USER, "password": "StrongPass123!"}
    r = test_client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else test_client.post(
        "/api/auth/login", json=creds).json()
    headers = {"Authorization": f"Bearer {data['access_token']}",
               "X-CSRF-Token": data["csrf_token"]}
    return test_client, headers, workspace, data["access_token"]


def test_watched_git_wiki_stale_and_bucket_api(client):
    test_client, h, workspace, _token = client
    repo = workspace / "repo"
    (repo / ".git" / "refs" / "heads").mkdir(parents=True)
    (repo / ".git" / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")
    (repo / ".git" / "refs" / "heads" / "main").write_text("b" * 40, encoding="utf-8")
    (repo / "README.md").write_text("# Repo quokka", encoding="utf-8")
    r = test_client.post("/api/knowledge/watched-folders", headers=h, json={
        "path": str(repo), "kind": "git", "poll_interval_minutes": 15})
    assert r.status_code == 200, r.text
    source = r.json()["source"]
    assert source["kind"] == "git" and source["source_ref"].startswith("main@")
    assert source["poll_interval_minutes"] == 15 and source["stale"] is False
    # Change a file -> stale check marks it without syncing.
    (repo / "README.md").write_text("# Repo quokka edited", encoding="utf-8")
    (repo / "new.md").write_text("brand new", encoding="utf-8")
    r = test_client.post(
        f"/api/knowledge/watched-folders/{source['id']}/check", headers=h, json={})
    assert r.status_code == 200, r.text
    check = r.json()["stale_check"]
    assert check["stale"] is True and check["changed"] == 1 and check["added"] == 1
    assert r.json()["source"]["stale"] is True
    # Re-sync clears stale.
    r = test_client.post(
        f"/api/knowledge/watched-folders/{source['id']}/sync", headers=h, json={})
    assert r.status_code == 200 and r.json()["source"]["stale"] is False
    # Bucket refused honestly.
    r = test_client.post("/api/knowledge/watched-folders", headers=h, json={
        "path": str(repo), "kind": "bucket"})
    assert r.status_code == 422 and "bucket" in r.json()["detail"].lower()


def test_app_mode_and_partial_rerun_api(client):
    test_client, h, _ws, _token = client
    definition = {
        "nodes": [
            {"id": "greet", "type": "text",
             "config": {"template": "Hello {{input.name}}"}},
            {"id": "shout", "type": "transform", "config": {"op": "upper"}},
        ],
        "edges": [{"from": "greet", "to": "shout"}],
    }
    r = test_client.post("/api/workflows", headers=h,
                         json={"name": "Greeter", "definition": definition, "enabled": True})
    assert r.status_code == 201, r.text
    wf_id = r.json()["id"]
    r = test_client.get(f"/api/workflows/{wf_id}/app", headers=h)
    assert [i["name"] for i in r.json()["inputs"]] == ["name"]
    r = test_client.post(f"/api/workflows/{wf_id}/app/run", headers=h,
                         json={"inputs": {"bogus": 1}})
    assert r.status_code == 422
    r = test_client.post(f"/api/workflows/{wf_id}/app/run", headers=h,
                         json={"inputs": {}})
    assert r.status_code == 422  # missing required
    r = test_client.post(f"/api/workflows/{wf_id}/app/run", headers=h,
                         json={"inputs": {"name": "Ada"}})
    assert r.status_code == 202, r.text
    run_id = r.json()["id"]
    # Background run completes via TestClient portal; poll briefly.
    for _ in range(50):
        run = test_client.get(
            f"/api/workflows/{wf_id}/runs/{run_id}", headers=h).json()
        if run["status"] in ("succeeded", "failed"):
            break
    assert run["status"] == "succeeded", run
    assert run["node_results"]["greet"]["fingerprint"]
    # Partial re-run with no definition change reuses everything.
    r = test_client.post(
        f"/api/workflows/{wf_id}/runs/{run_id}/rerun-changed",
        headers=h, json={})
    assert r.status_code == 202, r.text
    assert r.json()["plan"]["rerun"] == []
    assert set(r.json()["plan"]["reuse"]) == {"greet", "shout"}


def test_local_serve_unavailable_is_honest(client, monkeypatch):
    test_client, h, _ws, _token = client
    monkeypatch.setattr(settings, "LM_STUDIO_BASE_URL", "http://127.0.0.1:9/v1")
    monkeypatch.setattr(settings, "VLLM_BASE_URL", "http://127.0.0.1:9/v1")
    for engine in ("lm-studio", "vllm"):
        r = test_client.post(f"/api/models/{engine}/serve", headers=h, json={})
        assert r.status_code == 503, r.text
        assert "not reachable" in r.json()["detail"]
    r = test_client.get("/api/models/local-engines", headers=h)
    assert r.status_code == 200
    assert r.json()["engines"]["lm-studio"]["reachable"] is False


def test_interactive_and_teaching_profile_api(client):
    test_client, h, _ws, _token = client
    r = test_client.post("/api/learn/interactive", headers=h, json={
        "type": "visualization",
        "spec": {"title": "T", "series": [{"label": "a", "value": 1}]},
        "material": "grounding text"})
    assert r.status_code == 200, r.text
    assert r.json()["material_grounded"] is True
    r = test_client.put("/api/learn/teaching-profile", headers=h,
                        json={"level": "beginner", "pace": "slow"})
    assert r.status_code == 200 and r.json()["profile"]["level"] == "beginner"
    r = test_client.get("/api/learn/teaching-profile", headers=h)
    assert r.json()["profile"]["pace"] == "slow"
    r = test_client.put("/api/learn/teaching-profile", headers=h,
                        json={"level": "wizard"})
    assert r.status_code == 422


def test_ws_fanout_snapshot_and_auth(client):
    test_client, _h, _ws, token = client
    with test_client.websocket_connect("/api/runs/events/ws") as ws:
        ws.send_json({"type": "auth", "token": token})
        snapshot = ws.receive_json()
        assert snapshot["type"] == "snapshot" and "runs" in snapshot
        ws.send_text("ping")
        assert ws.receive_json()["type"] == "pong"
    fresh = TestClient(test_client.app)  # no session cookie
    with (pytest.raises(Exception),  # noqa: B017,PT011 — close 4401 surfaces as disconnect
          fresh.websocket_connect("/api/runs/events/ws") as ws):
        ws.send_json({"type": "auth", "token": "wrong"})
        ws.receive_json()


def test_streaming_blind_frames_carry_letters_only(client, monkeypatch):
    test_client, h, _ws, _token = client
    import backend.llm as llm_mod

    async def fake_stream(model_id, messages, db, **kwargs):
        assert kwargs.get("routing_rules") is False  # blind integrity
        yield f"I am {model_id} answering."

    monkeypatch.setattr(llm_mod, "stream_completion", fake_stream)
    r = test_client.post("/api/compare/stream", headers=h, json={
        "prompt": "hi", "models": ["prov::alpha-model", "prov::beta-model"],
        "blind": True})
    assert r.status_code == 200, r.text
    body = r.text
    assert "alpha-model" not in body and "beta-model" not in body
    assert '"letter": "A"' in body and '"letter": "B"' in body
    assert '"blind": true' in body
