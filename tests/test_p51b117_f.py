"""P51B117-F automation/workflow runtime plain states + docs.

Re-probed first at base 0efc799ff: automation integrations
echoed the typed kind ("Invalid integration type: SECRETXYZ.
Use: slack, github, webhook_out"), spoke secret/credential/
owner/repo/trigger_id/http(s), silently cut an over-long
name/target, and stored/returned raw post errors
("ConnectError: ..."); workflow runtime steps (the batch
111-F honest remaining) echoed typed values ("unknown
transform op: SECRETXYZ", "wait until 'SECRETXYZ' is not an
ISO time", file paths by repr) and spoke node/database
session/max_items/ISO/JSON jargon with bare fragments.
Docs re-based to batches 1-116 / 0efc799ff. Tabs/journeys
live results are in P51B117-F.md.
"""
import asyncio
import json
import os
import re
import sys
from collections import Counter
from pathlib import Path

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

_JARGON = ("SECRETXYZ", "webhook_out", "Invalid integration",
           "credential", "owner/repo", "trigger_id",
           "http(s)", "personal access token", "incoming-webhook",
           "unknown transform", "unknown memory", "unknown node",
           "database session", "max_items", "ISO time",
           "not JSON", "http_fetch", "http_request",
           "secret-like", "file step path", "data_transform",
           "date_time", "task_list", "steps must be",
           "node must be", "mode must be", "unknown event",
           "not resumable", "already being resumed",
           "corrupt", "ConnectError", "Integration is disabled",
           "Trigger not found", "no step named")


def _plain(message):
    assert message and message.endswith("."), message
    for word in _JARGON:
        assert word not in message, (word, message)
    return message


def test_engines_plain_no_echo(tmp_path, monkeypatch):
    from backend import workflows as wf
    from backend.automation_integrations import (
        _plain_post_error,
        normalize_integration_type,
        validate_integration,
    )
    from backend.automations import plain_failure_detail
    from backend.config import settings

    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path)
    (tmp_path / "hello.txt").write_text("hi\n", encoding="utf-8")

    # Integration validation: plain, no echo; plain words work.
    for args in (
            ("SECRETXYZ", "", "x"), ("slack", "#r", None),
            ("slack", "#r", "SECRETXYZ"),
            ("github", "SECRETXYZ", "x"),
            ("github", "acme/sangam", ""),
            ("webhook_out", "SECRETXYZ", None),
            ("github", "acme/sangam", "x", "  ")):
        _plain(validate_integration(*args))
    assert validate_integration(
        "webhook", "https://example.com/hook", None) is None
    assert validate_integration(
        "webhook out", "https://example.com/hook", None) is None
    assert validate_integration(
        "Slack", "#r", "https://hooks.slack.com/x") is None
    assert validate_integration(
        "github", "acme/sangam", "x") is None
    assert normalize_integration_type("Webhook Out") == "webhook_out"
    _plain(_plain_post_error(
        ConnectionError("SECRETXYZ https://example.com/x")))
    _plain(_plain_post_error(RuntimeError(
        "This Slack connection has no webhook address saved, "
        "so nothing was posted. Edit the connection and "
        "paste the address Slack gave you.")))
    _plain(plain_failure_detail(
        RuntimeError("sqlite3.OperationalError: SECRETXYZ")))

    # Workflow runtime steps: refusals plain, valid unchanged.
    async def node(ntype, config, run_input=None, outputs=None):
        return await wf._run_node(
            {"id": "s1", "type": ntype, "config": config},
            run_input or {}, outputs or {})

    async def refusals():
        for ntype, config, run_input in (
                ("transform", {"op": "SECRETXYZ"}, None),
                ("memory_save",
                 {"content": "hi", "kind": "SECRETXYZ"}, None),
                ("memory_save", {"content": " "}, None),
                ("retrieve",
                 {"query": "x", "file_ids": ["f1"]}, None),
                ("llm", {"prompt": " "}, None),
                ("llm", {"prompt": "hi"}, None),
                ("agent", {"task": " ", "team": "t"}, None),
                ("agent", {"task": "hi", "team": "t"}, None),
                ("condition",
                 {"left": "1", "right": "x", "op": "<"}, None),
                ("loop", {"items": "[1,2,3]",
                          "item_template": "{{item}}",
                          "max_items": 2}, None),
                ("extract", {"pattern": "[SECRETXYZ",
                             "source": "input.text"},
                 {"text": "abc"}),
                ("extract", {"json_path": "a"},
                 {"text": "not structured SECRETXYZ"}),
                ("wait", {"until": "SECRETXYZ"}, None),
                ("wait", {"until": "2999-01-01T00:00:00Z"}, None),
                ("notify", {"channel": "inbox", "title": " ",
                            "message": " "}, None),
                ("notify", {"channel": "inbox", "title": "t",
                            "message": "m"}, None),
                ("calendar_create",
                 {"title": " ", "starts_at": "2030-01-01"}, None),
                ("note_create", {"title": " ", "body": " "}, None),
                ("email", {"to": " ", "subject": "s"}, None),
                ("file_read", {"path": "nope123.txt"}, None),
                ("file_list", {"path": "nope123"}, None),
                ("file_list", {"path": " "}, None),
                ("knowledge_search", {"query": " "}, None),
                ("image_generate", {"prompt": " "}, None),
                ("voice_speak", {"text": " "}, None),
                ("data_transform",
                 {"op": "aggregate",
                  "items": list(range(100001))}, None),
                ("date_time",
                 {"op": "add", "value": "SECRETXYZ"}, None),
                ("task_create", {"title": " "}, None),
                ("SECRETXYZ", {}, None),
                ("workflow", {"workflow_id": "SECRETXYZ"}, None)):
            try:
                await node(ntype, config, run_input)
            except wf.WorkflowError as exc:
                _plain(str(exc))
            else:  # pragma: no cover - a bad shape was accepted
                raise AssertionError((ntype, config))
        # Valid shapes still pass, unchanged.
        assert await node(
            "transform", {"op": "upper"}, {"text": "hi"}) == "HI"
        assert (await node(
            "condition", {"left": "2", "right": "1", "op": ">"})
        )["branch"] == "true"
        assert (await node(
            "file_read", {"path": "hello.txt"}))["content"] == "hi\n"
        assert (await node(
            "data_transform",
            {"op": "aggregate", "items": [1, 2, 3]}))["value"] == 3
        outputs, _results, error = await wf.execute_definition(
            {"nodes": [{"id": "a", "type": "text",
                        "config": {"template": "hello"}}],
             "edges": []}, {})
        assert error is None and outputs["a"] == "hello"

    asyncio.run(refusals())

    # Helpers + grouped steps + workspace paths.
    for call in (
            lambda: wf.plan_rerun_from_step(
                {"nodes": [{"id": "a", "type": "text",
                            "config": {"template": "x"}}],
                 "edges": []}, {}, "SECRETXYZ"),
            lambda: wf._workspace_path("x" * 300 + ".txt",
                                       for_write=True),
            lambda: wf._workspace_path("", for_write=True),
            lambda: wf._workspace_path("CON.txt", for_write=True),
            lambda: wf._workspace_path("../SECRETXYZ"),
            lambda: wf._workspace_path(".env"),
            lambda: wf.validate_definition(
                {"subgraphs": {"other": {
                    "nodes": [{"id": "a", "type": "text",
                               "config": {}}], "edges": []}},
                 "nodes": [{"id": "x", "type": "subgraph",
                            "config": {"subgraph": "SECRETXYZ"}}],
                 "edges": []})):
        try:
            call()
        except wf.WorkflowError as exc:
            _plain(str(exc))
        else:  # pragma: no cover
            raise AssertionError(call)

    async def helper_refusals():
        for coro in (
                wf.playground_step(
                    {"nodes": [{"id": "a", "type": "text",
                                "config": {"template": "x"}}],
                     "edges": []}, {}, steps=99),
                wf.test_single_node("SECRETXYZ", {}),
                wf.ai_assist("SECRETXYZ", "x"),
                wf.event_trigger_fingerprint(
                    "SECRETXYZ", {}, None, "u1"),
                wf._integration_secret(None, None, "SECRETXYZ")):
            try:
                await coro
            except wf.WorkflowError as exc:
                _plain(str(exc))
            else:  # pragma: no cover
                raise AssertionError(coro)

    asyncio.run(helper_refusals())
    _plain(wf._plain_failure_text(
        RuntimeError("sqlite3.OperationalError: SECRETXYZ")))


def test_integrations_and_workflow_api_plain_states(
        tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import (
        Base,
        get_engine,
        reset_engine_for_testing,
    )
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/p51b117f.db")
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path / "up"))
    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path)
    reset_engine_for_testing()
    app = create_app()

    async def _create():
        async with get_engine().begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create())
    client = TestClient(app, raise_server_exceptions=False)
    data = client.post(
        "/api/auth/register",
        json={"username": "p51b117f_user",
              "password": "StrongPass123!"}).json()
    headers = {"Authorization": f"Bearer {data['access_token']}",
               "X-CSRF-Token": data["csrf_token"]}

    def refused(response, status=422):
        assert response.status_code == status, response.text
        _plain(response.json()["detail"])

    # Integration refusals plain, no echo.
    for payload in (
            {"type": "SECRETXYZ", "name": "x", "target": "y"},
            {"type": "slack", "name": "x", "target": "#r"},
            {"type": "slack", "name": "x", "target": "#r",
             "secret": "SECRETXYZ"},
            {"type": "github", "name": "x", "target": "SECRETXYZ",
             "secret": "x"},
            {"type": "webhook_out", "name": "x",
             "target": "SECRETXYZ"},
            {"type": "webhook_out", "name": "n" * 201,
             "target": "https://example.com/hook"},
            {"type": "webhook_out", "name": "x",
             "target": "https://example.com/" + "a" * 500},
            {"type": "webhook_out", "name": "x",
             "target": "https://example.com/hook",
             "trigger_id": "nopeSECRETXYZ"}):
        refused(client.post("/api/automation-integrations",
                            headers=headers, json=payload))

    # Plain-word kind saves canonical; valid shape unchanged.
    made = client.post(
        "/api/automation-integrations", headers=headers,
        json={"type": "webhook", "name": "Hook",
              "target": "https://example.com/hook",
              "enabled": False})
    assert made.status_code == 201, made.text
    assert made.json()["type"] == "webhook_out"
    intg_id = made.json()["id"]

    # Kind cannot change; disabled test refuses plainly.
    refused(client.put(
        f"/api/automation-integrations/{intg_id}",
        headers=headers,
        json={"type": "github", "name": "Hook",
              "target": "acme/sangam", "secret": "x"}))
    refused(client.post(
        f"/api/automation-integrations/{intg_id}/test",
        headers=headers, json={}), 409)
    attempts = client.get(
        f"/api/automation-integrations/{intg_id}/attempts",
        headers=headers)
    assert attempts.status_code == 200, attempts.text
    assert attempts.json()["attempts"] == []

    # Valid workflow still saves; bad step kind plain.
    good = {"name": "Morning",
            "definition": {"nodes": [
                {"id": "a", "type": "text",
                 "config": {"template": "hello"}}],
                "edges": []},
            "trigger": "manual", "enabled": False}
    saved = client.post("/api/workflows", headers=headers,
                        json=good)
    assert saved.status_code == 201, saved.text
    refused(client.post(
        "/api/workflows", headers=headers,
        json={**good, "definition": {"nodes": [
            {"id": "a", "type": "explodeSECRETXYZ",
             "config": {}}], "edges": []}}))


def test_docs_current_to_batch116():
    def read(rel):
        return (_ROOT / rel).read_text(encoding="utf-8")
    for rel in ("README.md", "docs/README.md",
                "docs/planning/HANDOVER.md", "ARCHITECTURE.md"):
        text = read(rel)
        assert "0efc799ff" in text, rel
        assert "d0a0b1e8a" in text, rel  # batch-115 seam, history
        assert "729" in text and "4 Partial" in text, rel
    assert "batches 1–116 merged" in read("README.md")
    assert "1,553" in read("README.md")
    assert "3,968 commits" in read("ARCHITECTURE.md")
    assert "450,245" in read("ARCHITECTURE.md")
    assert "1,081 B headroom" in read("ARCHITECTURE.md")
    index = read("docs/README.md")
    assert "1,072 tracked" in index and "1,067 tracked" in index
    assert "| `docs/planning/` | 1,016 |" in index
    assert "956 → 961" in index
    assert "952 → 956" in index
    links = read("docs/planning/ALL_GIVEN_LINKS.md")
    nums = [int(n) for n in re.findall(r"^\|\s*(\d+)\s*\|",
                                       links, re.M)]
    assert nums == list(range(1, 123))
    assert "count stays 122" in links
    assert "0efc799ff" in links
    assert "batches 19–126" in links
    rows = json.loads(read(
        "docs/planning/FEATURE_TRACEABILITY.json"))
    assert Counter(r["observed_status"] for r in rows) == {
        "Implemented": 729, "Partially implemented": 4}
