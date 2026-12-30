"""P9-AUTO — n8n-class automation builder over the existing engine.

Trigger/action node library, plain-language palette categories,
pin/mock data, continue-on-error, per-node input inspection,
test-one-step, AI drafting (mock model, never auto-saves/activates),
event triggers, run caps. Human building works with no model at all.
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
from backend.graph_canvas import node_catalog, templates  # noqa: E402
from backend.main import create_app  # noqa: E402
from backend.workflows import (  # noqa: E402
    WorkflowError,
    execute_definition,
    validate_definition,
    validate_workflow_trigger,
)

USER = "p9auto_user"

def _enable_wf(client, headers, wid):
    """Suite Y1: workflows are born off; owner switches on, acking
    any send steps the effect preview shows."""
    got = client.get(f"/api/workflows/{wid}", headers=headers).json()
    preview = client.get(f"/api/workflows/{wid}/effect-preview",
                         headers=headers).json()
    r = client.put(f"/api/workflows/{wid}", headers=headers, json={
        "name": got["name"], "definition": got["definition"],
        "enabled": True,
        "effect_ack_hash": preview.get("effect_ack_hash")})
    assert r.status_code == 200, r.text
    return wid



def run_def(definition, run_input=None, **kw):
    return asyncio.run(execute_definition(definition, run_input or {}, **kw))


# ------------------------------------------------------------- node library
def test_trigger_set_switch_merge_split_wait_chain():
    definition = {"nodes": [
        {"id": "start", "type": "trigger", "config": {"kind": "manual"}},
        {"id": "data", "type": "set_data",
         "config": {"fields": {"name": "{{input.name}}", "n": "7"}}},
        {"id": "pick", "type": "switch",
         "config": {"value": "{{nodes.data.n}}",
                    "cases": [{"equals": "7", "label": "seven"}],
                    "default": "other"}},
        {"id": "items", "type": "split",
         "config": {"source": "input.tags"}},
        {"id": "pause", "type": "wait", "config": {"seconds": 0}},
        {"id": "both", "type": "merge", "config": {}},
    ], "edges": [
        {"from": "start", "to": "data"}, {"from": "data", "to": "pick"},
        {"from": "start", "to": "items"}, {"from": "pick", "to": "pause"},
        {"from": "pause", "to": "both"}, {"from": "items", "to": "both"},
    ]}
    outputs, results, error = run_def(
        definition, {"name": "Ada", "tags": ["a", "b"]})
    assert error is None, results
    assert outputs["start"]["kind"] == "manual"
    assert outputs["data"] == {"name": "Ada", "n": 7}
    assert outputs["pick"] == {"branch": "seven", "value": 7}
    assert outputs["items"] == {"items": ["a", "b"], "count": 2}
    assert outputs["both"]["pause"]["waited_seconds"] == 0
    assert outputs["both"]["items"]["count"] == 2
    # Per-node input inspection: upstream outputs recorded.
    assert results["pick"]["input"]["nodes"]["data"]["name"] == "Ada"


def test_on_error_continue_and_pin_data():
    definition = {"nodes": [
        {"id": "boom", "type": "code",
         "config": {"expression": "1/0"}, "on_error": "continue"},
        {"id": "after", "type": "text",
         "config": {"template": "still ran {{nodes.boom.error}}"}},
        {"id": "pinned", "type": "http_fetch",
         "config": {"url": "https://example.com"},
         "pinned_output": {"mock": True}},
    ], "edges": [{"from": "boom", "to": "after"}]}
    outputs, results, error = run_def(definition)
    assert error is None
    assert results["boom"]["status"] == "failed_continued"
    assert "still ran" in outputs["after"]
    assert outputs["pinned"] == {"mock": True}
    assert results["pinned"]["pinned"] is True


def test_on_error_stop_is_default_and_validated():
    bad = {"nodes": [{"id": "a", "type": "text", "config": {},
                      "on_error": "explode"}], "edges": []}
    with pytest.raises(WorkflowError, match="choose what happens if it fails"):
        validate_definition(bad)


def test_http_request_mock_transport_and_ssrf_refused(monkeypatch):
    # P15 pinned the request to the validated address; P31 seam
    # re-points this mock from the long-gone workflows.async_client
    # to ingest_url.pinned_stream, the seam production actually uses.
    from contextlib import asynccontextmanager

    import backend.ingest_url as ingest

    @asynccontextmanager
    async def fake_pinned_stream(target, method, *, headers=None,
                                 content=None, timeout=None, **kw):
        assert method == "POST"
        assert headers["x-test"] == "1"
        assert target.url == "https://api.example.com/hook"
        yield httpx.Response(201, json={"ok": True})

    monkeypatch.setattr(ingest, "pinned_stream", fake_pinned_stream)
    definition = {"nodes": [
        {"id": "call", "type": "http_request", "config": {
            "method": "POST", "url": "https://api.example.com/hook",
            "headers": {"x-test": "1"}, "body": '{"a": 1}'}},
    ], "edges": []}
    # validate_url resolves DNS; example.com is public — if offline the
    # guard may refuse, which is also honest. Accept either outcome but
    # never a silent success without the mock.
    from backend.effect_kernel import workflow_effect_binding
    from backend.workflows import _expanded
    outputs, results, error = run_def(
        definition,
        effect_ack_hash=workflow_effect_binding(_expanded(definition)).binding_hash)
    if error is None:
        assert outputs["call"]["status"] == 201
        assert outputs["call"]["json"] == {"ok": True}
    local = {"nodes": [
        {"id": "call", "type": "http_request", "config": {
            "method": "GET", "url": "http://127.0.0.1:9/admin"}},
    ], "edges": []}
    _o, _r, error = run_def(
        local,
        effect_ack_hash=workflow_effect_binding(_expanded(local)).binding_hash)
    assert error and "inside this computer or home network" in error.lower()


def test_diagram_and_file_nodes(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path)
    definition = {"nodes": [
        {"id": "pic", "type": "diagram",
         "config": {"source": "graph TD\n A-->B"}},
        {"id": "save", "type": "file_write",
         "config": {"path": "notes/out.txt",
                    "content": "diagram ok: {{nodes.pic.ok}}"}},
        {"id": "read", "type": "file_read",
         "config": {"path": "notes/out.txt"}},
    ], "edges": [{"from": "pic", "to": "save"},
                 {"from": "save", "to": "read"}]}
    outputs, _r, error = run_def(definition)
    assert error is None
    assert outputs["pic"]["ok"] is True
    assert outputs["read"]["content"] == "diagram ok: True"
    escape = {"nodes": [{"id": "x", "type": "file_read",
                         "config": {"path": "../secret.txt"}}], "edges": []}
    _o, _r, error = run_def(escape)
    assert error and "workspace" in error.lower()


def test_email_send_requires_explicit_confirmation():
    send = {"nodes": [{"id": "m", "type": "email",
                       "config": {"to": "a@example.com", "subject": "Hi",
                                  "body": "hello", "mode": "send"}}],
            "edges": []}
    with pytest.raises(WorkflowError, match="would send email by itself"):
        validate_definition(send)
    draft = {"nodes": [{"id": "m", "type": "email",
                        "config": {"to": "a@example.com", "subject": "Hi",
                                   "body": "hello", "mode": "draft"}}],
             "edges": []}
    assert validate_definition(draft) == ["m"]


def test_trigger_kinds_and_workflow_trigger_validation():
    for kind in ("manual", "schedule", "webhook", "email", "calendar",
                 "file", "chat", "form"):
        d = {"nodes": [{"id": "s", "type": "trigger",
                        "config": {"kind": kind}}], "edges": []}
        assert validate_definition(d) == ["s"]
    assert validate_workflow_trigger("manual") is None
    assert validate_workflow_trigger("event:email") is None
    assert validate_workflow_trigger("event:file") is None
    assert validate_workflow_trigger("daily@09:00") is None
    assert validate_workflow_trigger("event:nope") is not None
    assert validate_workflow_trigger("whenever") is not None


def test_catalog_plain_categories_and_templates():
    catalog = node_catalog()
    categories = {e["category"] for e in catalog}
    assert {"Start", "Do", "Think (AI)", "Decide", "Data", "Send"} <= categories
    types = {e["type"] for e in catalog}
    assert {"trigger", "http_request", "notify", "set_data", "switch",
            "merge", "split", "wait", "calendar_create", "note_create",
            "email", "diagram", "file_read", "file_write",
            "knowledge_search", "image_generate", "voice_speak"} <= types
    for template in templates():
        assert validate_definition(template["definition"]), template["id"]
    ids = {t["id"] for t in templates()}
    assert {"daily-reminder", "webhook-to-notify", "form-to-note"} <= ids


# ------------------------------------------------------------------- API
@pytest.fixture()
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


FLOW = {"nodes": [
    {"id": "start", "type": "trigger", "config": {"kind": "manual"},
     "x": 20, "y": 20},
    {"id": "shout", "type": "transform", "config": {"op": "upper"},
     "x": 280, "y": 20},
    {"id": "tell", "type": "notify",
     "config": {"channel": "inbox", "title": "Done",
                "message": "{{nodes.shout}}"}, "x": 540, "y": 20},
], "edges": [{"from": "start", "to": "shout"},
             {"from": "shout", "to": "tell"}]}


def test_hand_built_flow_runs_and_inspects(client):
    test_client, h = client
    r = test_client.post("/api/workflows", headers=h, json={
        "name": "Shout and tell", "definition": FLOW, "trigger": "manual"})
    assert r.status_code == 201, r.text
    wf_id = r.json()["id"]
    _enable_wf(test_client, h, wf_id)
    r = test_client.post(f"/api/workflows/{wf_id}/run", headers=h,
                         json={"input": {"text": "hello"}})
    assert r.status_code == 202, r.text
    run_id = r.json()["id"]
    run = test_client.get(
        f"/api/workflows/{wf_id}/runs/{run_id}", headers=h).json()
    assert run["status"] == "succeeded", run
    assert run["node_results"]["shout"]["output"] == "HELLO"
    assert run["node_results"]["tell"]["input"]["nodes"]["shout"] == "HELLO"
    assert run["node_results"]["tell"]["output"]["channel"] == "inbox"


def test_calendar_note_email_draft_nodes(client):
    test_client, h = client
    definition = {"nodes": [
        {"id": "cal", "type": "calendar_create", "config": {
            "title": "Dentist", "starts_at": "2030-01-01T10:00:00Z",
            "ends_at": "2030-01-01T11:00:00Z"}},
        {"id": "note", "type": "note_create", "config": {
            "title": "Idea", "body": "from automation"}},
        {"id": "mail", "type": "email", "config": {
            "to": "a@example.com", "subject": "Hi", "body": "hello",
            "mode": "draft"}},
    ], "edges": []}
    r = test_client.post("/api/workflows", headers=h, json={
        "name": "Life admin", "definition": definition})
    assert r.status_code == 201, r.text
    wf_id = r.json()["id"]
    _enable_wf(test_client, h, wf_id)
    run_id = test_client.post(
        f"/api/workflows/{wf_id}/run", headers=h, json={"input": {}}).json()["id"]
    run = test_client.get(
        f"/api/workflows/{wf_id}/runs/{run_id}", headers=h).json()
    assert run["status"] == "succeeded", run
    assert run["output"]["cal"]["title"] == "Dentist"
    assert run["output"]["note"]["title"] == "Idea"
    assert run["output"]["mail"]["status"] == "draft"


def test_test_one_step_endpoint(client):
    test_client, h = client
    r = test_client.post("/api/workflows/test-node", headers=h, json={
        "node": {"id": "shout", "type": "transform",
                 "config": {"op": "upper"}},
        "input": {"text": "hi"}, "node_outputs": {}})
    assert r.status_code == 200, r.text
    assert r.json()["output"] == "HI"
    r = test_client.post("/api/workflows/test-node", headers=h, json={
        "node": {"id": "x", "type": "nope", "config": {}}, "input": {}})
    assert r.status_code == 422


def test_run_cap_per_day(client):
    test_client, h = client
    definition = dict(FLOW)
    definition["settings"] = {"max_runs_per_day": 1}
    wf_id = test_client.post("/api/workflows", headers=h, json={
        "name": "Capped", "definition": definition}).json()["id"]
    _enable_wf(test_client, h, wf_id)
    first = test_client.post(f"/api/workflows/{wf_id}/run", headers=h,
                             json={"input": {"text": "a"}})
    assert first.status_code == 202
    second = test_client.post(f"/api/workflows/{wf_id}/run", headers=h,
                              json={"input": {"text": "b"}})
    assert second.status_code == 429, second.text


def test_event_trigger_create_and_bad_trigger_refused(client):
    test_client, h = client
    r = test_client.post("/api/workflows", headers=h, json={
        "name": "On mail", "definition": FLOW, "trigger": "event:email"})
    assert r.status_code == 201, r.text
    assert r.json()["trigger"] == "event:email"
    assert r.json()["next_run"] is None
    r = test_client.post("/api/workflows", headers=h, json={
        "name": "Bad", "definition": FLOW, "trigger": "event:nope"})
    assert r.status_code == 422


def _mock_model(monkeypatch, reply):
    from backend import llm

    async def fake_default(db, user_id=None):
        return "mock-model"

    async def fake_stream(model, messages, db, temperature=0.7, user_id=None):
        yield reply

    monkeypatch.setattr(llm, "default_model_id", fake_default)
    monkeypatch.setattr(llm, "stream_completion", fake_stream)


def test_ai_draft_with_mock_model_never_saves(client, monkeypatch):
    test_client, h = client
    _mock_model(monkeypatch, (
        '{"name": "Morning shout", "definition": {"nodes": ['
        '{"id": "start", "type": "trigger", "config": {"kind": "schedule"}},'
        '{"id": "tell", "type": "notify", "config": {"channel": "inbox",'
        ' "title": "Morning", "message": "Good morning"}}],'
        ' "edges": [{"from": "start", "to": "tell"}]}}'))
    before = len(test_client.get("/api/workflows", headers=h).json()["workflows"])
    r = test_client.post("/api/workflows/ai-assist", headers=h, json={
        "mode": "draft", "description": "Every morning tell me good morning"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["saved"] is False and body["activated"] is False
    assert validate_definition(body["definition"])
    after = len(test_client.get("/api/workflows", headers=h).json()["workflows"])
    assert after == before


def test_ai_explain_and_no_model_honest(client, monkeypatch):
    test_client, h = client
    _mock_model(monkeypatch, "This flow shouts your text, then notifies you.")
    r = test_client.post("/api/workflows/ai-assist", headers=h, json={
        "mode": "explain", "description": "What does this do?",
        "definition": FLOW})
    assert r.status_code == 200, r.text
    assert "shouts" in r.json()["explanation"]

    from backend import llm

    async def no_model(db, user_id=None):
        return None

    monkeypatch.setattr(llm, "default_model_id", no_model)
    r = test_client.post("/api/workflows/ai-assist", headers=h, json={
        "mode": "draft", "description": "anything"})
    assert r.status_code == 409, r.text
    assert "model" in r.json()["detail"].lower()
    # No-AI journey still works: hand-build + run with no model.
    wf_id = test_client.post("/api/workflows", headers=h, json={
        "name": "By hand", "definition": FLOW}).json()["id"]
    _enable_wf(test_client, h, wf_id)
    run_id = test_client.post(
        f"/api/workflows/{wf_id}/run", headers=h,
        json={"input": {"text": "no ai needed"}}).json()["id"]
    run = test_client.get(
        f"/api/workflows/{wf_id}/runs/{run_id}", headers=h).json()
    assert run["status"] == "succeeded"


def test_llm_structured_output(client, monkeypatch):
    test_client, h = client
    _mock_model(monkeypatch, '{"city": "Pune", "temp": 31}')
    definition = {"nodes": [
        {"id": "ask", "type": "llm", "config": {
            "prompt": "Weather as JSON", "output_format": "json"}},
    ], "edges": []}
    wf_id = test_client.post("/api/workflows", headers=h, json={
        "name": "Structured", "definition": definition}).json()["id"]
    _enable_wf(test_client, h, wf_id)
    run_id = test_client.post(
        f"/api/workflows/{wf_id}/run", headers=h, json={"input": {}}).json()["id"]
    run = test_client.get(
        f"/api/workflows/{wf_id}/runs/{run_id}", headers=h).json()
    assert run["status"] == "succeeded", run
    assert run["output"]["ask"] == {"city": "Pune", "temp": 31}
