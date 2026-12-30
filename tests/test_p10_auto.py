"""P10-AUTO — automation builder depth.

More step types over surfaces Sangam already has (files, calendar,
email draft-never-send + inbox list, notes, tasks, data transforms,
dates), per-step error handling (retry with exponential backoff,
continue-on-error, error branch edges), run history inspection +
re-run from a step, plain-language templates gallery, and
import/export JSON with secrets scrubbed. Hand-building works with
no AI; AI drafting still never saves/activates (P9-AUTO, re-pinned
here only via templates/import staying paused).
"""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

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
    parse_workflow_bundle,
    plan_rerun_from_step,
    validate_definition,
    workflow_bundle,
)

USER = "p10auto_user"


def run_def(definition, run_input=None, **kw):
    return asyncio.run(execute_definition(definition, run_input or {}, **kw))


# ------------------------------------------------------------ new steps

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


def test_data_transform_filter_sort_pick_aggregate():
    definition = {"nodes": [
        {"id": "rows", "type": "set_data", "config": {"fields": {
            "items": [{"name": "b", "n": 2}, {"name": "a", "n": 5},
                      {"name": "c", "n": 5}]}}},
        {"id": "big", "type": "data_transform", "config": {
            "source": "nodes.rows.items", "op": "filter",
            "field": "n", "compare": ">=", "value": 5}},
        {"id": "names", "type": "data_transform", "config": {
            "source": "nodes.big.items", "op": "sort",
            "field": "name"}},
        {"id": "picked", "type": "data_transform", "config": {
            "source": "nodes.names.items", "op": "pick",
            "fields": ["name"]}},
        {"id": "total", "type": "data_transform", "config": {
            "source": "nodes.rows.items", "op": "aggregate",
            "field": "n", "fn": "sum"}},
        {"id": "uniq", "type": "data_transform", "config": {
            "source": "input.tags", "op": "dedupe"}},
    ], "edges": [{"from": "rows", "to": "big"}, {"from": "big", "to": "names"},
                 {"from": "names", "to": "picked"},
                 {"from": "rows", "to": "total"}]}
    outputs, _r, error = run_def(definition, {"tags": ["x", "x", "y"]})
    assert error is None
    assert [i["name"] for i in outputs["big"]["items"]] == ["a", "c"]
    assert outputs["picked"]["items"] == [{"name": "a"}, {"name": "c"}]
    assert outputs["total"] == {"value": 12, "count": 3, "fn": "sum"}
    assert outputs["uniq"]["items"] == ["x", "y"]
    bad = {"nodes": [{"id": "x", "type": "data_transform",
                      "config": {"op": "explode"}}], "edges": []}
    with pytest.raises(WorkflowError, match="filter, sort"):
        validate_definition(bad)


def test_date_time_and_condition_ops():
    definition = {"nodes": [
        {"id": "when", "type": "date_time", "config": {
            "op": "add", "value": "2030-01-01T09:00:00Z",
            "days": 2, "hours": 3}},
        {"id": "check", "type": "condition", "config": {
            "left": "{{input.word}}", "op": "starts_with",
            "right": "nam"}},
        {"id": "empty", "type": "condition", "config": {
            "left": "{{input.missing}}", "op": "is_empty", "right": ""}},
    ], "edges": []}
    outputs, _r, error = run_def(definition, {"word": "namaste"})
    assert error is None
    assert outputs["when"]["iso"].startswith("2030-01-03T12:00")
    assert outputs["when"]["date"] == "2030-01-03"
    assert outputs["check"] == {"branch": "true", "value": True}
    assert outputs["empty"]["value"] is True


def test_file_list_and_append_stay_in_workspace(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path)
    (tmp_path / "notes").mkdir()
    (tmp_path / "notes" / "a.txt").write_text("one\n", encoding="utf-8")
    (tmp_path / "notes" / "b.md").write_text("two\n", encoding="utf-8")
    definition = {"nodes": [
        {"id": "list", "type": "file_list",
         "config": {"path": "notes", "pattern": "*.txt"}},
        {"id": "log", "type": "file_append",
         "config": {"path": "notes/a.txt", "content": "more\n"}},
        {"id": "read", "type": "file_read",
         "config": {"path": "notes/a.txt"}},
    ], "edges": [{"from": "list", "to": "log"}, {"from": "log", "to": "read"}]}
    outputs, _r, error = run_def(definition)
    assert error is None
    assert outputs["list"]["files"] == ["notes/a.txt"]
    assert outputs["read"]["content"] == "one\nmore\n"
    escape = {"nodes": [{"id": "x", "type": "file_list",
                         "config": {"path": ".."}}], "edges": []}
    _o, _r, error = run_def(escape)
    assert error and "workspace" in error.lower()


def test_loop_is_capped_honestly():
    definition = {"nodes": [
        {"id": "many", "type": "loop", "config": {
            "items": "{{input.items}}", "item_template": "{{item}}",
            "max_items": 2}},
    ], "edges": []}
    _o, _r, error = run_def(definition, {"items": [1, 2, 3]})
    assert error and "more than the 2 it allows" in error


# ------------------------------------------------------- error handling
def test_retry_with_exponential_backoff_records_attempts(monkeypatch):
    import backend.workflows as wf

    calls = {"n": 0}
    real = wf._run_node

    async def flaky(node, run_input, node_outputs, db=None, user_id=None):
        if node["id"] == "flaky":
            calls["n"] += 1
            if calls["n"] < 3:
                raise RuntimeError(f"try {calls['n']} failed")
            return "ok at last"
        return await real(node, run_input, node_outputs, db=db,
                          user_id=user_id)

    monkeypatch.setattr(wf, "_run_node", flaky)
    definition = {"nodes": [
        {"id": "flaky", "type": "text", "config": {"template": "x"},
         "retries": 3, "retry_delay_seconds": 0.01},
    ], "edges": []}
    outputs, results, error = run_def(definition)
    assert error is None
    assert outputs["flaky"] == "ok at last"
    assert results["flaky"]["attempts"] == 3
    assert results["flaky"]["retry_delays"] == [0.01, 0.02]
    assert len(results["flaky"]["attempt_errors"]) == 2
    assert results["flaky"]["duration_ms"] >= 0
    # Validation bounds.
    for node in ({"retries": 6}, {"retry_delay_seconds": 999},
                 {"on_error": "branch-please"}):
        bad = {"nodes": [{"id": "a", "type": "text", "config": {}, **node}],
               "edges": []}
        with pytest.raises(WorkflowError):
            validate_definition(bad)


def test_error_branch_edge_runs_only_on_failure():
    definition = {"nodes": [
        {"id": "boom", "type": "code", "config": {"expression": "1/0"},
         "on_error": "branch"},
        {"id": "rescue", "type": "text",
         "config": {"template": "rescued: {{nodes.boom.error}}"}},
        {"id": "happy", "type": "text",
         "config": {"template": "all good"}},
        {"id": "after", "type": "text",
         "config": {"template": "flow continued"}},
    ], "edges": [
        {"from": "boom", "to": "rescue", "on": "error"},
        {"from": "boom", "to": "happy", "on": "success"},
        {"from": "rescue", "to": "after"},
    ]}
    outputs, results, error = run_def(definition)
    assert error is None, results
    assert results["boom"]["status"] == "failed_branched"
    assert outputs["boom"]["branch"] == "error"
    assert "rescued" in outputs["rescue"]
    assert results["happy"]["status"] == "skipped"
    assert "error branch" in results["happy"]["reason"] \
        or "success" in results["happy"]["reason"]
    assert outputs["after"] == "flow continued"
    # Success path: error target is skipped, success target runs.
    ok = {"nodes": [
        {"id": "fine", "type": "text", "config": {"template": "hi"}},
        {"id": "rescue", "type": "text", "config": {"template": "no"}},
        {"id": "happy", "type": "text", "config": {"template": "yes"}},
    ], "edges": [{"from": "fine", "to": "rescue", "on": "error"},
                 {"from": "fine", "to": "happy", "on": "success"}]}
    outputs, results, error = run_def(ok)
    assert error is None
    assert results["rescue"]["status"] == "skipped"
    assert outputs["happy"] == "yes"
    bad = {"nodes": [{"id": "a", "type": "text", "config": {}},
                     {"id": "b", "type": "text", "config": {}}],
           "edges": [{"from": "a", "to": "b", "on": "maybe"}]}
    with pytest.raises(WorkflowError, match="on"):
        validate_definition(bad)


def test_plan_rerun_from_step():
    definition = {"nodes": [
        {"id": "a", "type": "text", "config": {"template": "a"}},
        {"id": "b", "type": "text", "config": {"template": "{{nodes.a}}b"}},
        {"id": "c", "type": "text", "config": {"template": "c"}},
        {"id": "side", "type": "text", "config": {"template": "s"}},
    ], "edges": [{"from": "a", "to": "b"}, {"from": "b", "to": "c"}]}
    old = {nid: {"status": "succeeded"} for nid in ("a", "b", "c", "side")}
    plan = plan_rerun_from_step(definition, old, "b")
    assert plan["rerun"] == ["b", "c"]
    assert sorted(plan["reuse"]) == ["a", "side"]
    with pytest.raises(WorkflowError, match="no step"):
        plan_rerun_from_step(definition, old, "nope")


# ------------------------------------------------- templates + bundle
def test_templates_gallery_plain_and_valid():
    gallery = templates()
    assert len(gallery) >= 14
    for template in gallery:
        assert template["category"], template["id"]
        assert isinstance(template["needs_ai"], bool), template["id"]
        assert validate_definition(template["definition"]), template["id"]
    ids = {t["id"] for t in gallery}
    assert {"morning-brief-no-ai", "unread-email-draft",
            "website-check-rescue", "weekly-review-note",
            "file-list-to-note"} <= ids
    by_id = {t["id"]: t for t in gallery}
    assert by_id["morning-brief-no-ai"]["needs_ai"] is False
    # The email template drafts, never sends.
    blob = str(by_id["unread-email-draft"]["definition"])
    assert "email_draft" in blob and "confirm_send" not in blob


def test_bundle_scrubs_secrets_and_plain_json_imports():
    definition = {"nodes": [
        {"id": "call", "type": "http_request", "config": {
            "method": "GET", "url": "https://example.com",
            "headers": {"Authorization": "Bearer hunter2-secret",
                        "X-Ok": "fine"},
            "api_key": "hunter2-secret"}},
    ], "edges": []}
    bundle = workflow_bundle("Mine", definition)
    assert "hunter2-secret" not in str(bundle)
    assert bundle["scrubbed"], "scrubbed paths are named honestly"
    name, imported = parse_workflow_bundle(bundle)
    assert name == "Mine"
    assert imported["nodes"][0]["config"]["headers"]["X-Ok"] == "fine"
    # Plain JSON shapes import too: {name, definition} and raw definition.
    name, imported = parse_workflow_bundle(
        {"name": "Plain", "definition": definition})
    assert name == "Plain"
    name, imported = parse_workflow_bundle(definition)
    assert imported["nodes"][0]["id"] == "call"


def test_catalog_covers_new_steps():
    types = {e["type"] for e in node_catalog()}
    assert {"data_transform", "date_time", "file_list", "file_append",
            "calendar_list", "note_search", "email_list", "email_draft",
            "task_create", "task_list"} <= types
    draft = next(e for e in node_catalog() if e["type"] == "email_draft")
    assert "never sends" in draft["description"].lower()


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


def test_owner_scoped_new_steps(client):
    test_client, h = client
    definition = {"nodes": [
        {"id": "task", "type": "task_create", "config": {
            "title": "Water plants", "priority": "high"}},
        {"id": "tasks", "type": "task_list", "config": {"limit": 5}},
        {"id": "note", "type": "note_create", "config": {
            "title": "Trip idea", "body": "Goa in winter"}},
        {"id": "found", "type": "note_search",
         "config": {"query": "goa"}},
        {"id": "cal", "type": "calendar_create", "config": {
            "title": "Dentist", "starts_at": "2030-01-01T10:00:00Z",
            "ends_at": "2030-01-01T11:00:00Z"}},
        {"id": "events", "type": "calendar_list",
         "config": {"days_ahead": 3650}},
        {"id": "mail", "type": "email_draft", "config": {
            "to": "a@example.com", "subject": "Hi",
            "body": "draft only"}},
        {"id": "inbox", "type": "email_list",
         "config": {"unread_only": True}},
    ], "edges": [{"from": "task", "to": "tasks"},
                 {"from": "note", "to": "found"},
                 {"from": "cal", "to": "events"}]}
    wf_id = test_client.post("/api/workflows", headers=h, json={
        "name": "Life steps", "definition": definition}).json()["id"]
    _enable_wf(test_client, h, wf_id)
    run_id = test_client.post(
        f"/api/workflows/{wf_id}/run", headers=h,
        json={"input": {}}).json()["id"]
    run = test_client.get(
        f"/api/workflows/{wf_id}/runs/{run_id}", headers=h).json()
    assert run["status"] == "succeeded", run
    assert run["output"]["tasks"]["tasks"][0]["title"] == "Water plants"
    assert run["output"]["found"]["notes"][0]["title"] == "Trip idea"
    assert run["output"]["events"]["events"][0]["title"] == "Dentist"
    assert run["output"]["mail"]["status"] == "draft"
    assert run["output"]["mail"]["sent"] is False
    assert run["output"]["inbox"] == {"emails": [], "count": 0}
    # History inspection: ordered steps with input/output/duration.
    steps = {s["node_id"]: s for s in run["steps"]}
    assert steps["task"]["status"] == "succeeded"
    assert "input" in steps["tasks"] and "output" in steps["tasks"]
    assert steps["tasks"]["duration_ms"] >= 0


def test_rerun_from_step_route(client):
    test_client, h = client
    definition = {"nodes": [
        {"id": "a", "type": "text", "config": {"template": "hello"}},
        {"id": "b", "type": "transform", "config": {"op": "upper"}},
        {"id": "c", "type": "text",
         "config": {"template": "got {{nodes.b}}"}},
    ], "edges": [{"from": "a", "to": "b"}, {"from": "b", "to": "c"}]}
    wf_id = test_client.post("/api/workflows", headers=h, json={
        "name": "Chain", "definition": definition}).json()["id"]
    _enable_wf(test_client, h, wf_id)
    run_id = test_client.post(
        f"/api/workflows/{wf_id}/run", headers=h,
        json={"input": {}}).json()["id"]
    r = test_client.post(
        f"/api/workflows/{wf_id}/runs/{run_id}/rerun-from-step",
        headers=h, json={"node_id": "b"})
    assert r.status_code == 202, r.text
    assert r.json()["plan"]["rerun"] == ["b", "c"]
    assert r.json()["plan"]["reuse"] == ["a"]
    new_run = test_client.get(
        f"/api/workflows/{wf_id}/runs/{r.json()['id']}", headers=h).json()
    assert new_run["status"] == "succeeded", new_run
    assert new_run["output"]["c"] == "got HELLO"
    r = test_client.post(
        f"/api/workflows/{wf_id}/runs/{run_id}/rerun-from-step",
        headers=h, json={"node_id": "nope"})
    assert r.status_code == 422


def test_template_and_import_stay_paused(client):
    test_client, h = client
    r = test_client.post(
        "/api/workflows/templates/morning-brief-no-ai/instantiate",
        headers=h, json={})
    assert r.status_code == 201, r.text
    assert r.json()["enabled"] is False
    assert r.json()["trigger"] == "manual"
    r = test_client.post("/api/workflows/import-bundle", headers=h, json={
        "bundle": {"name": "Plain import", "definition": {"nodes": [
            {"id": "a", "type": "text", "config": {"template": "hi"}}],
            "edges": []}}})
    assert r.status_code == 201, r.text
    assert r.json()["enabled"] is False
    # Export scrubs a literal credential header.
    wf_id = test_client.post("/api/workflows", headers=h, json={
        "name": "Secretly", "definition": {"nodes": [
            {"id": "call", "type": "http_request", "config": {
                "method": "GET", "url": "https://example.com",
                "headers": {"Authorization": "Bearer hunter2-secret"}}}],
            "edges": []}}).json()["id"]
    bundle = test_client.get(
        f"/api/workflows/{wf_id}/bundle", headers=h).json()
    assert "hunter2-secret" not in str(bundle)
