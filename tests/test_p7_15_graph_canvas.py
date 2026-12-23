"""Phase 7 P7-15 — graph canvas over the existing workflow engine.

Subgraphs compile to the flat DAG, templates instantiate, the
playground steps a checkpoint without persisting, the partial-rerun
plan previews against an unsaved draft, and the user-run graph-server
lane is honest when unconfigured and speaks submit/poll to a server
the user runs (mock transport — no live server, no bundled engine).
"""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import httpx
import pytest
from fastapi.testclient import TestClient

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend.config import settings  # noqa: E402
from backend.database import Base, get_engine, reset_engine_for_testing  # noqa: E402
from backend.graph_canvas import (  # noqa: E402
    GraphCanvasError,
    expand_definition,
    node_catalog,
    poll_external,
    probe_external,
    submit_external,
    templates,
    validate_external_prompt,
)
from backend.main import create_app  # noqa: E402
from backend.workflows import (  # noqa: E402
    NODE_TYPES,
    WorkflowError,
    app_form_schema,
    execute_definition,
    plan_partial_rerun,
    playground_step,
    validate_definition,
)

USER = "p715_user"
GREET = {
    "nodes": [
        {"id": "greet", "type": "text", "config": {"template": "Hello {{input.name}}"}},
        {"id": "shout", "type": "transform", "config": {"op": "upper"}},
    ],
    "edges": [{"from": "greet", "to": "shout"}],
}


# ------------------------------------------------------------------ catalogue
def test_catalog_covers_every_engine_node_type_plus_subgraph():
    catalog = {entry["type"]: entry for entry in node_catalog()}
    assert set(catalog) == NODE_TYPES | {"subgraph"}
    assert len(NODE_TYPES) >= 15
    for entry in catalog.values():
        assert entry["label"] and entry["description"] and entry["fields"]


def test_every_template_validates():
    assert len(templates()) >= 5
    for template in templates():
        order = validate_definition(template["definition"])
        assert order, template["id"]


def test_branch_template_runs_one_side():
    template = next(t for t in templates() if t["id"] == "branch-on-size")
    outputs, results, error = asyncio.run(
        execute_definition(template["definition"], {"n": 3}))
    assert error is None
    assert outputs["small"] == "3 is small"
    assert results["big"]["status"] == "skipped"


# ------------------------------------------------------------------ subgraphs
def test_subgraph_template_expands_and_runs():
    template = next(t for t in templates() if t["id"] == "reuse-a-subgraph")
    expanded = expand_definition(template["definition"])
    ids = {n["id"] for n in expanded["nodes"]}
    assert {"first__tidy", "first__title", "second__title", "report"} <= ids
    outputs, _results, error = asyncio.run(execute_definition(
        template["definition"], {"one": "  hello world ", "two": " bye now "}))
    assert error is None
    assert outputs["report"] == "Hello World / Bye Now"


def test_subgraph_unknown_and_recursive_refused():
    unknown = {"subgraphs": {"other": {"nodes": [{"id": "a", "type": "text", "config": {}}], "edges": []}}, "nodes": [
        {"id": "x", "type": "subgraph", "config": {"subgraph": "nope"}}],
        "edges": []}
    with pytest.raises(WorkflowError, match="does not know"):
        validate_definition(unknown)
    recursive = {
        "subgraphs": {"loop": {"nodes": [
            {"id": "again", "type": "subgraph", "config": {"subgraph": "loop"}}],
            "edges": []}},
        "nodes": [{"id": "x", "type": "subgraph", "config": {"subgraph": "loop"}}],
        "edges": []}
    with pytest.raises(WorkflowError, match="contains itself"):
        validate_definition(recursive)


def test_subgraph_app_form_and_partial_plan_use_expanded_ids():
    template = next(t for t in templates() if t["id"] == "reuse-a-subgraph")
    schema = app_form_schema(template["definition"], "Reuse")
    assert {i["name"] for i in schema["inputs"]} == {"one", "two"}
    outputs, results, error = asyncio.run(execute_definition(
        template["definition"], {"one": " a b ", "two": " c d "}))
    assert error is None
    plan = plan_partial_rerun(template["definition"], results)
    assert plan["rerun"] == []
    assert "report" in plan["reuse"]


def test_plain_definition_unchanged_by_expansion():
    assert expand_definition(GREET) is GREET


# ----------------------------------------------------------------- playground
def test_playground_steps_one_node_at_a_time():
    async def run():
        first = await playground_step(GREET, {"name": "ada"})
        assert first["done"] is False and first["next_node"] == "shout"
        assert first["outputs"] == {"greet": "Hello ada"}
        second = await playground_step(
            GREET, {"name": "ada"}, first["outputs"], first["node_results"])
        assert second["done"] is True and second["next_node"] is None
        assert second["outputs"]["shout"] == "HELLO ADA"
        # Succeeded nodes are reused, not re-executed: a changed input
        # does not rewrite the checkpointed first node.
        third = await playground_step(
            GREET, {"name": "bo"}, first["outputs"], first["node_results"], steps=50)
        assert third["outputs"]["greet"] == "Hello ada"
    asyncio.run(run())


def test_playground_rejects_bad_steps_and_cycles():
    with pytest.raises(WorkflowError, match="steps"):
        asyncio.run(playground_step(GREET, {}, steps=0))
    cyclic = {"nodes": GREET["nodes"],
              "edges": [{"from": "greet", "to": "shout"},
                        {"from": "shout", "to": "greet"}]}
    with pytest.raises(WorkflowError, match="loop back"):
        asyncio.run(playground_step(cyclic, {}))


# ------------------------------------------------------------- external lane
def _transport(handler):
    return httpx.MockTransport(handler)


def test_external_submit_poll_probe_with_mock_server():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/system_stats":
            return httpx.Response(200, json={"devices": [{"name": "GPU 0"}]})
        if request.url.path == "/prompt":
            return httpx.Response(200, json={"prompt_id": "p-1", "node_errors": {}})
        if request.url.path == "/history/p-1":
            return httpx.Response(200, json={"p-1": {
                "status": {"completed": True, "status_str": "success"},
                "outputs": {"9": {"images": [{"filename": "out.png"}]}}}})
        return httpx.Response(404)

    async def run():
        transport = _transport(handler)
        probe = await probe_external("http://127.0.0.1:8188", transport=transport)
        assert probe["reachable"] is True and probe["devices"] == ["GPU 0"]
        queued = await submit_external(
            "http://127.0.0.1:8188",
            {"1": {"class_type": "Example", "inputs": {}}}, transport=transport)
        assert queued == {"prompt_id": "p-1", "status": "queued"}
        done = await poll_external("http://127.0.0.1:8188", "p-1", transport=transport)
        assert done["status"] == "succeeded"
        assert done["outputs"] == {"9": ["out.png"]}
        running = await poll_external(
            "http://127.0.0.1:8188", "p-unknown",
            transport=_transport(lambda _r: httpx.Response(200, json={})))
        assert running["status"] == "running"
    asyncio.run(run())


def test_external_prompt_validation_and_node_errors():
    with pytest.raises(GraphCanvasError, match="class_type"):
        validate_external_prompt({"1": {"inputs": {}}})
    with pytest.raises(GraphCanvasError, match="non-empty"):
        validate_external_prompt({})
    transport = _transport(lambda _r: httpx.Response(
        200, json={"prompt_id": "p", "node_errors": {"1": "bad"}}))
    with pytest.raises(GraphCanvasError, match="node errors"):
        asyncio.run(submit_external(
            "http://127.0.0.1:8188", {"1": {"class_type": "X"}},
            transport=transport))


# ------------------------------------------------------------------- API level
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
    return test_client, headers


def test_catalog_templates_playground_api(client):
    test_client, h = client
    r = test_client.get("/api/workflows/catalog", headers=h)
    assert r.status_code == 200, r.text
    assert len(r.json()["node_types"]) >= 16
    r = test_client.get("/api/workflows/templates", headers=h)
    assert r.status_code == 200
    template_id = r.json()["templates"][0]["id"]
    r = test_client.post(
        f"/api/workflows/templates/{template_id}/instantiate",
        headers=h, json={})
    assert r.status_code == 201, r.text
    assert r.json()["definition"]["nodes"]
    r = test_client.post("/api/workflows/templates/nope/instantiate",
                         headers=h, json={})
    assert r.status_code == 404
    # Playground step over an unsaved definition.
    r = test_client.post("/api/workflows/playground/step", headers=h, json={
        "definition": GREET, "input": {"name": "ada"}, "steps": 1})
    assert r.status_code == 200, r.text
    step = r.json()
    assert step["next_node"] == "shout" and step["done"] is False
    r = test_client.post("/api/workflows/playground/step", headers=h, json={
        "definition": GREET, "input": {"name": "ada"},
        "outputs": step["outputs"], "node_results": step["node_results"],
        "steps": 5})
    assert r.json()["done"] is True
    assert r.json()["outputs"]["shout"] == "HELLO ADA"


def test_rerun_plan_preview_api(client):
    test_client, h = client
    r = test_client.post("/api/workflows", headers=h,
                         json={"name": "Greeter", "definition": GREET, "enabled": True})
    wf_id = r.json()["id"]
    r = test_client.post(f"/api/workflows/{wf_id}/run", headers=h,
                         json={"input": {"name": "Ada"}})
    run_id = r.json()["id"]
    for _ in range(50):
        run = test_client.get(
            f"/api/workflows/{wf_id}/runs/{run_id}", headers=h).json()
        if run["status"] in ("succeeded", "failed"):
            break
    assert run["status"] == "succeeded", run
    # Unchanged draft: everything reusable, nothing executed.
    r = test_client.post(
        f"/api/workflows/{wf_id}/runs/{run_id}/rerun-plan",
        headers=h, json={"definition": GREET})
    assert r.status_code == 200, r.text
    assert r.json()["plan"]["rerun"] == []
    # Edited first node: it and its downstream re-run.
    edited = {"nodes": [
        {"id": "greet", "type": "text", "config": {"template": "Hi {{input.name}}"}},
        GREET["nodes"][1]], "edges": GREET["edges"]}
    r = test_client.post(
        f"/api/workflows/{wf_id}/runs/{run_id}/rerun-plan",
        headers=h, json={"definition": edited})
    assert set(r.json()["plan"]["rerun"]) == {"greet", "shout"}


def test_external_lane_honest_unconfigured_and_local_only(client):
    test_client, h = client
    r = test_client.get("/api/workflows/external/status", headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["configured"] is False
    assert "Not configured" in r.json()["detail"]
    r = test_client.post("/api/workflows/external/submit", headers=h,
                         json={"prompt": {"1": {"class_type": "X"}}})
    assert r.status_code == 409
    # Public hosts are refused: the lane only talks to the user's LAN.
    r = test_client.put("/api/workflows/external/config", headers=h,
                        json={"base_url": "https://example.com:8188"})
    assert r.status_code == 422
    r = test_client.put("/api/workflows/external/config", headers=h,
                        json={"base_url": "http://127.0.0.1:9"})
    assert r.status_code == 200 and r.json()["configured"] is True
    r = test_client.get("/api/workflows/external/status", headers=h)
    assert r.json()["configured"] is True
    assert r.json()["reachable"] is False  # nothing listens on port 9
    r = test_client.put("/api/workflows/external/config", headers=h,
                        json={"base_url": ""})
    assert r.json()["configured"] is False
