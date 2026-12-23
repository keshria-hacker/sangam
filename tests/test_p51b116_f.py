"""P51B116-F design-project + code-agent routes plain states + docs.

Probed first at base d0a0b1e8a: design claim/serve said
"Bad project id" / "Bad filename" / bare "Not found" /
"Not a preview asset"; the run routes echoed typed
values ("Unknown ponytail mode: 'secretxyz'",
"scope is not a directory: nopeSECRETXYZ",
"Unknown model: SECRETXYZ", ghost-text "(SECRETXYZ)"),
plan marks echoed step ids, code-map said "query must
be 'explain' or 'path'; for path use target='A -> B'",
code lookups echoed file names ("No such file: ...",
"secret-like"), and the depth helpers echoed actions,
permission modes, branch names and refused field names
with field-name fragments ("max_parallel must be a
whole number", "key_path must be ..."). Docs re-based
to batches 1-115 / d0a0b1e8a. Tabs/journeys live
results are in P51B116-F.md.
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

_JARGON = ("SECRETXYZ", "secretxyz", "Bad project", "Bad filename",
           "Not a preview asset", "Outside design project",
           "not a directory", "git repository", "lifecycle",
           "annotatable", "query must be", "target=",
           "secret-like", "No such file", "LSP-lite",
           "identifier", "max_parallel", "key_path",
           "Refused fields", "Invalid branch", "Invalid ref",
           "environment must be", "tasks must be",
           "must be text", "Pane URL", "embedded credentials",
           "No such browser", "No such machine",
           "decision must be", "unknown step:",
           "annotated twice", "idempotency_key",
           "reserved prefix", "tool calling to use Agent mode.\"",
           "Model did not answer:")


def _plain(message):
    assert message and message.endswith("."), message
    for word in _JARGON:
        assert word not in message, (word, message)
    return message


def test_engines_plain_no_echo(tmp_path):
    from backend.agent_runtime.ponytail import (
        validate_ponytail_mode,
    )
    from backend.code_depth import (
        CodeDepthError,
        classify_approval,
        deploy_plan,
        headless_argv,
        machine_add,
        pane_act,
        pane_create,
        plan_batch,
        pr_preview_plan,
    )
    from backend.code_graph import explain, find_path
    from backend.code_lsp import document_symbols
    from backend.code_workspace import WorkspaceError
    from backend.plan_annotation import apply_annotations
    from backend.run_guardrails import clean_client_idempotency_key

    (tmp_path / "hello.py").write_text("def greet():\n    return 1\n", encoding="utf-8")
    steps = [{"id": "step-1", "text": "Do it"}]
    graph = {"symbols": {}, "edges": []}
    for call in (
            lambda: validate_ponytail_mode("SECRETXYZ"),
            lambda: apply_annotations(
                task="t", steps=steps, decision="SECRETXYZ",
                annotations=[]),
            lambda: apply_annotations(
                task="t", steps=steps, decision="approve",
                annotations=[{"step_id": "SECRETXYZ"}]),
            lambda: apply_annotations(
                task="t", steps=steps, decision="approve",
                annotations=[{"step_id": "step-1"},
                             {"step_id": "step-1"}]),
            lambda: apply_annotations(
                task="t", steps=[], decision="approve",
                annotations=[]),
            lambda: document_symbols(tmp_path, "nopeSECRETXYZ.py"),
            lambda: document_symbols(tmp_path, ".env"),
            lambda: pane_create("owner1", "SECRETXYZ"),
            lambda: pane_create(
                "owner1", "https://user:SECRETXYZ@example.com/"),
            lambda: pane_act("owner1", "nope", "SECRETXYZ"),
            lambda: plan_batch("SECRETXYZ"),
            lambda: plan_batch([]),
            lambda: plan_batch(["t"], "SECRETXYZ"),
            lambda: headless_argv("t", "SECRETXYZ"),
            lambda: classify_approval("SECRETXYZ", "read_file", {}),
            lambda: pr_preview_plan("SECRETXYZ..x"),
            lambda: deploy_plan("SECRETXYZ", "main"),
            lambda: deploy_plan("preview", "SECRETXYZ..x"),
            lambda: machine_add(
                "owner1", "m", "example.com", "u", 22,
                "~/.ssh/id", SECRETXYZ="x"),
            lambda: machine_add(
                "owner1", "m", "bad host!", "u", 22, ""),
            lambda: machine_add(
                "owner1", "m", "example.com", "u", 99999, ""),
            lambda: machine_add(
                "owner1", "m", "example.com", "u", 22,
                "relative/SECRETXYZ"),
            lambda: clean_client_idempotency_key(
                "sangam-idem:SECRETXYZ"),
    ):
        try:
            call()
        except (ValueError, WorkspaceError) as exc:
            _plain(str(exc))
        else:  # pragma: no cover - a bad shape was accepted
            raise AssertionError(call)
    _plain(explain("SECRETXYZ", graph)["error"])
    _plain(find_path("SECRETXYZ", "other", graph)["error"])
    # Valid + plain-word shapes unchanged.
    assert validate_ponytail_mode("light") == "lite"
    assert validate_ponytail_mode("none") == "off"
    assert validate_ponytail_mode("full") == "full"
    done = apply_annotations(task="t", steps=steps,
                             decision="accept", annotations=[])
    assert done["status"] == "approved"
    assert document_symbols(tmp_path, "hello.py")["symbols"]
    assert plan_batch(["t1", "t2"])["count"] == 2
    assert headless_argv("t", "ask first")[-3] == "ask"
    assert deploy_plan("live", "main")["environment"] == "production"
    assert pr_preview_plan("feature/x")["branch"] == "feature/x"
    assert classify_approval("ask first", "read_file",
                             {})["decision"] == "allow"
    pane = pane_create("owner116f", "https://example.com/", "Ex")
    acted = pane_act("owner116f", pane["id"], "follow-up",
                     {"task": "look"})
    assert acted["actions"][-1]["action"] == "follow_up"
    try:
        pane_act("owner116f", pane["id"], "SECRETXYZ")
    except CodeDepthError as exc:
        _plain(str(exc))


def test_design_and_code_agent_api_plain_states(tmp_path,
                                                monkeypatch):
    from backend.config import settings
    from backend.database import (
        Base,
        get_engine,
        reset_engine_for_testing,
    )
    from backend.main import create_app
    from fastapi.testclient import TestClient

    ws = tmp_path / "ws"
    design = ws / "designs" / "proj1"
    design.mkdir(parents=True)
    (ws / "hello.py").write_text("def greet():\n    return 1\n", encoding="utf-8")
    (design / "index.html").write_text("<html><body>hi</body></html>", encoding="utf-8")
    (design / "style.css").write_text("body{}", encoding="utf-8")
    (design / "notes.txt").write_text("nope", encoding="utf-8")
    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/p51b116f.db")
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path / "up"))
    monkeypatch.setattr(settings, "WORKSPACE_ROOT", ws)
    reset_engine_for_testing()
    app = create_app()

    async def _create():
        async with get_engine().begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create())
    client = TestClient(app, raise_server_exceptions=False)
    data = client.post(
        "/api/auth/register",
        json={"username": "p51b116f_user",
              "password": "StrongPass123!"}).json()
    headers = {"Authorization": f"Bearer {data['access_token']}",
               "X-CSRF-Token": data["csrf_token"]}

    def refused(response, status=422):
        assert response.status_code == status, response.text
        _plain(response.json()["detail"])

    # Design project: valid claim/serve unchanged, refusals plain.
    refused(client.post("/api/designs/bad%20SECRETXYZ!/claim",
                        headers=headers), 400)
    refused(client.post("/api/designs/nopeSECRETXYZ/claim",
                        headers=headers), 404)
    claimed = client.post("/api/designs/proj1/claim",
                          headers=headers)
    assert claimed.status_code == 200, claimed.text
    assert claimed.json()["legacy"] is True
    again = client.post("/api/designs/proj1/claim", headers=headers)
    assert again.status_code == 200 and again.json()["legacy"] is False
    page = client.get("/api/designs/proj1/index.html", headers=headers)
    assert page.status_code == 200 and "hi" in page.text
    css = client.get("/api/designs/proj1/style.css", headers=headers)
    assert css.status_code == 200 and "body" in css.text
    refused(client.get("/api/designs/bad%20SECRETXYZ!/index.html",
                       headers=headers), 400)
    refused(client.get("/api/designs/proj1/..%2FSECRETXYZ.html",
                       headers=headers), 400)
    refused(client.get("/api/designs/proj1/nopeSECRETXYZ.html",
                       headers=headers), 404)
    refused(client.get("/api/designs/proj1/notes.txt",
                       headers=headers), 404)
    refused(client.get("/api/designs/nopeSECRETXYZ/index.html",
                       headers=headers), 404)

    # Code-agent / agent run refusals.
    for payload, status in (
            ({"task": " "}, 422),
            ({"task": "x"}, 400),
            ({"task": "x", "model": "m", "mode": "SECRETXYZ"}, 422),
            ({"task": "x", "model": "m",
              "ponytail_mode": "SECRETXYZ"}, 422),
            ({"task": "x", "model": "m", "ponytail_mode": "lite",
              "lifecycle": True}, 422),
            ({"task": "x", "model": "m", "mode": "review",
              "lifecycle": True}, 422),
            ({"task": "x", "model": "m",
              "skip_stages": ["SECRETXYZ"]}, 422),
            ({"task": "x", "model": "m",
              "approval_gates": ["build"]}, 422),
            ({"task": "x", "model": "m", "lifecycle": True,
              "approval_gates": ["SECRETXYZ"]}, 422),
            ({"task": "x", "model": "m", "fresh_review": True}, 422),
            ({"task": "x", "model": "m",
              "permission_mode": "SECRETXYZ"}, 422),
            ({"task": "x", "model": "m", "permission_mode": "plan",
              "lifecycle": True}, 422),
            ({"task": "x", "model": "m", "scope": "../SECRETXYZ"}, 422),
            ({"task": "x", "model": "m", "scope": "hello.py"}, 422),
            ({"task": "x", "model": "m",
              "scope": "nopeSECRETXYZ"}, 422),
            ({"task": "x", "model": "m", "isolate": True}, 422),
            ({"task": "x", "model": "m",
              "idempotency_key": "sangam-idem:SECRETXYZ"}, 422),
    ):
        refused(client.post("/api/code-agent/run", headers=headers,
                            json=payload), status)
    refused(client.post("/api/agent/run", headers=headers,
                        json={"message": " "}))
    refused(client.post("/api/agent/run", headers=headers,
                        json={"message": "hi",
                              "model": "SECRETXYZ"}), 400)
    refused(client.post(
        "/api/code-agent/plan/decide", headers=headers,
        json={"run_id": "nopeSECRETXYZ",
              "decision": "SECRETXYZ"}), 404)
    refused(client.post("/api/agent/approve/nopeSECRETXYZ",
                        headers=headers, json={"approved": True}),
            404)
    refused(client.post(
        "/api/agent/plan/decide", headers=headers,
        json={"approval_id": "nopeSECRETXYZ",
              "decision": "SECRETXYZ"}), 404)

    # Code map / debt / code lookups.
    mapped = client.post("/api/code-agent/code-map", headers=headers,
                         json={"query": "SECRETXYZ",
                               "target": "SECRETXYZ"})
    assert mapped.status_code == 200, mapped.text
    _plain(mapped.json()["error"])
    debt = client.get("/api/code-agent/debt", headers=headers)
    assert debt.status_code == 200, debt.text
    refused(client.post("/api/code-agent/lsp", headers=headers,
                        json={"method": "SECRETXYZ",
                              "path": "hello.py"}))
    refused(client.post("/api/code-agent/lsp", headers=headers,
                        json={"method": "definition",
                              "path": "hello.py",
                              "symbol": "SECRETXYZ!"}))
    refused(client.post("/api/code-agent/lsp", headers=headers,
                        json={"method": "outline",
                              "path": "nopeSECRETXYZ.py"}))
    refused(client.post("/api/code-agent/lsp", headers=headers,
                        json={"method": "outline", "path": ".env"}))
    refused(client.post("/api/code-agent/lsp", headers=headers,
                        json={"method": "tidy", "path": "hello.py"}))
    outline = client.post("/api/code-agent/lsp", headers=headers,
                          json={"method": "outline",
                                "path": "hello.py"})
    assert outline.status_code == 200, outline.text
    assert outline.json()["symbols"]

    # Ghost / next-edit unknown model, no echo.
    refused(client.post("/api/code-agent/ghost-text",
                        headers=headers,
                        json={"prefix": "x=",
                              "model": "SECRETXYZ"}))
    refused(client.post("/api/code-agent/next-edit",
                        headers=headers,
                        json={"path": "hello.py",
                              "content": "x=1\n",
                              "model": "SECRETXYZ"}))

    # Depth helpers.
    for url, payload in (
            ("/api/code-agent/depth/panes",
             {"data": {"url": "SECRETXYZ"}}),
            ("/api/code-agent/depth/panes",
             {"data": {"url":
                       "https://user:SECRETXYZ@example.com/"}}),
            ("/api/code-agent/depth/panes/nopeSECRETXYZ/act",
             {"data": {"action": "SECRETXYZ"}}),
            ("/api/code-agent/depth/batch/plan",
             {"data": {"tasks": []}}),
            ("/api/code-agent/depth/batch/plan",
             {"data": {"tasks": "SECRETXYZ"}}),
            ("/api/code-agent/depth/batch/plan",
             {"data": {"tasks": ["t"],
                       "max_parallel": "SECRETXYZ"}}),
            ("/api/code-agent/depth/batch/plan",
             {"data": {"tasks": ["t"],
                       "permission_mode": "SECRETXYZ"}}),
            ("/api/code-agent/depth/machines",
             {"data": {"name": "m", "host": "example.com",
                       "user": "u", "port": "SECRETXYZ",
                       "key_path": "~/.ssh/id"}}),
            ("/api/code-agent/depth/machines",
             {"data": {"name": "m", "host": "example.com",
                       "user": "u", "port": 22,
                       "key_path": "~/.ssh/id",
                       "SECRETXYZ": "x"}}),
            ("/api/code-agent/depth/helpers",
             {"data": {"kind": "SECRETXYZ"}}),
            ("/api/code-agent/depth/helpers",
             {"data": {"kind": "pr-preview",
                       "branch": "SECRETXYZ..x"}}),
            ("/api/code-agent/depth/helpers",
             {"data": {"kind": "deploy",
                       "environment": "SECRETXYZ",
                       "ref": "main"}}),
            ("/api/code-agent/depth/helpers",
             {"data": {"kind": "deploy",
                       "environment": "preview",
                       "ref": "SECRETXYZ..x"}}),
            ("/api/code-agent/depth/helpers",
             {"data": {"kind": "classify", "mode": "SECRETXYZ",
                       "tool": "read_file"}}),
    ):
        refused(client.post(url, headers=headers, json=payload))
    pane = client.post("/api/code-agent/depth/panes",
                       headers=headers,
                       json={"data": {"url": "https://example.com/",
                                      "label": "Ex"}})
    assert pane.status_code == 201, pane.text
    batch = client.post("/api/code-agent/depth/batch/plan",
                        headers=headers,
                        json={"data": {"tasks": ["t1", "t2"],
                                       "permission_mode":
                                       "ask first"}})
    assert batch.status_code == 200, batch.text
    assert batch.json()["count"] == 2


def test_docs_current_to_batch115():
    def read(rel):
        return (_ROOT / rel).read_text(encoding="utf-8")
    for rel in ("README.md", "docs/README.md",
                "docs/planning/HANDOVER.md", "ARCHITECTURE.md"):
        text = read(rel)
        assert "d0a0b1e8a" in text, rel
        assert "fd73398f0" in text, rel  # batch-114 seam, history
        assert "729" in text and "4 Partial" in text, rel
    assert "batches 1–115 merged" in read("README.md")
    assert "1,549" in read("README.md")
    assert "3,958 commits" in read("ARCHITECTURE.md")
    assert "450,245" in read("ARCHITECTURE.md")
    assert "1,081 B headroom" in read("ARCHITECTURE.md")
    index = read("docs/README.md")
    assert "1,067 tracked" in index and "1,063 tracked" in index
    assert "| `docs/planning/` | 1,016 |" in index
    assert "952 → 956" in index
    assert "946 → 952" in index
    links = read("docs/planning/ALL_GIVEN_LINKS.md")
    nums = [int(n) for n in re.findall(r"^\|\s*(\d+)\s*\|",
                                       links, re.M)]
    assert nums == list(range(1, 123))
    assert "count stays 122" in links
    assert "d0a0b1e8a" in links
    assert "batches 19–126" in links
    rows = json.loads(read(
        "docs/planning/FEATURE_TRACEABILITY.json"))
    assert Counter(r["observed_status"] for r in rows) == {
        "Implemented": 729, "Partially implemented": 4}
