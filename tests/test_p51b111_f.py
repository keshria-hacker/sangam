"""P51B111-F features/workflow plain states + docs.

Probed first at base 96ac47f66: workflow save errors echoed the
typed step type / connection / event trigger back and spoke
field names (definition.nodes, config.prompt, timeout_seconds,
on_error, max_runs_per_day, integers, JSON object, code node:
invalid expression: ... (<unknown>, line 1)); skill output
errors echoed the output text; run-control answers said
"run is <status>, not running/cancellable". Docs re-based to
batches 1-110 / 96ac47f66. Tabs/journeys live results are in
P51B111-F.md.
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

_JARGON = ("definition", "config.", "node ", "nodes", "integer",
           "object", "JSON", "code node", "timeout_seconds",
           "on_error", "max_runs_per_day", "SECRETXYZ", "op must",
           "must be one of", "Invalid", "unknown name")


def _plain(message):
    assert message and message.endswith("."), message
    for word in _JARGON:
        assert word not in message, (word, message)
    return message


def _step(**kw):
    node = {"id": "a", "type": "text", "config": {"text": "hi"}}
    node.update(kw)
    return node


def test_workflow_validators_plain_no_echo():
    from backend.workflows import (
        WorkflowError,
        eval_code_expression,
        parse_workflow_bundle,
        validate_definition,
        validate_workflow_trigger,
    )

    bad_definitions = [
        [],
        {"nodes": []},
        {"nodes": [_step()], "settings": "x"},
        {"nodes": [_step()],
         "settings": {"max_runs_per_day": 0}},
        {"nodes": [_step()], "edges": "x"},
        {"nodes": [_step(), _step()]},
        {"nodes": [_step(type="explodeSECRETXYZ")]},
        {"nodes": [_step(config=[])]},
        {"nodes": [_step(retries=99)]},
        {"nodes": [_step(timeout_seconds=0)]},
        {"nodes": [_step(on_error="shrugSECRETXYZ")]},
        {"nodes": [_step(type="transform",
                          config={"op": "shoutSECRETXYZ"})]},
        {"nodes": [_step()],
         "edges": [{"from": "a", "to": "ghostSECRETXYZ"}]},
        {"nodes": [_step()], "edges": [{"from": "a", "to": "a"}]},
        {"nodes": [_step(), _step(id="b")],
         "edges": [{"from": "a", "to": "b"},
                   {"from": "b", "to": "a"}]},
        {"nodes": [_step(type="llm", config={})]},
        {"nodes": [_step(type="tool",
                          config={"tool": "hackSECRETXYZ"})]},
        {"nodes": [_step(type="condition", config={
            "op": "approxSECRETXYZ", "left": "1", "right": "2"})]},
        {"nodes": [_step(type="crawl", config={
            "url": "https://x.example", "max_pages": "many"})]},
        {"nodes": [_step(type="email", config={
            "to": "a@b.c", "subject": "s",
            "mode": "blastSECRETXYZ"})]},
        {"nodes": [_step(type="wait",
                          config={"seconds": "soonSECRETXYZ"})]},
        {"nodes": [_step(type="extract",
                          config={"pattern": "([SECRETXYZ"})]},
        {"nodes": [_step(type="data_transform",
                          config={"op": "explodeSECRETXYZ"})]},
        {"nodes": [_step(type="skill", config={
            "skill": "s", "output_type": "weirdSECRETXYZ"})]},
    ]
    for definition in bad_definitions:
        try:
            validate_definition(definition)
        except WorkflowError as exc:
            _plain(str(exc))
        else:  # pragma: no cover - a bad shape saved
            raise AssertionError(definition)

    _plain(validate_workflow_trigger(""))
    _plain(validate_workflow_trigger("event:telepathySECRETXYZ"))
    assert validate_workflow_trigger("manual") is None
    assert validate_workflow_trigger("event:email") is None

    for bundle in ("nopeSECRETXYZ", {"x": 1},
                   {"format": "otherSECRETXYZ", "nodes": []}):
        try:
            parse_workflow_bundle(bundle)
        except WorkflowError as exc:
            _plain(str(exc))
        else:  # pragma: no cover
            raise AssertionError(bundle)

    for expression in ("1 +* SECRETXYZ", "SECRETXYZ + 1", "1/0"):
        try:
            eval_code_expression(expression, {})
        except WorkflowError as exc:
            _plain(str(exc))
        else:  # pragma: no cover
            raise AssertionError(expression)
    assert eval_code_expression("1 + 2", {}) == 3

    # A valid workflow still validates.
    assert validate_definition({"nodes": [_step()]}) == ["a"]


def test_workflow_api_plain_states(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/p51b111f.db")
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path / "up"))
    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path)
    reset_engine_for_testing()
    app = create_app()

    async def _create():
        async with get_engine().begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create())
    client = TestClient(app, raise_server_exceptions=False)
    creds = {"username": "p51b111f_user",
             "password": "StrongPass123!"}
    data = client.post("/api/auth/register", json=creds).json()
    headers = {"Authorization": f"Bearer {data['access_token']}",
               "X-CSRF-Token": data["csrf_token"]}
    good = {"name": "Morning",
            "definition": {"nodes": [_step()], "edges": []},
            "trigger": "manual", "enabled": False}

    for payload in (
            {**good, "definition": {"nodes": [
                _step(type="explodeSECRETXYZ")]}},
            {**good, "definition": {"nodes": []}},
            {**good, "trigger": "event:telepathySECRETXYZ"}):
        r = client.post("/api/workflows", headers=headers,
                        json=payload)
        assert r.status_code == 422, r.text
        _plain(r.json()["detail"])

    bad_status = client.get(
        "/api/workflow-runs?status=weirdSECRETXYZ",
        headers=headers)
    assert bad_status.status_code == 422, bad_status.text
    _plain(bad_status.json()["detail"])

    # A valid workflow still saves.
    made = client.post("/api/workflows", headers=headers, json=good)
    assert made.status_code == 201, made.text


def test_docs_current_to_batch110():
    def read(rel):
        return (_ROOT / rel).read_text(encoding="utf-8")
    for rel in ("README.md", "docs/README.md",
                "docs/planning/HANDOVER.md", "ARCHITECTURE.md"):
        text = read(rel)
        assert "96ac47f66" in text, rel
        assert "6193601a6" in text, rel  # batch-109 seam, history
        assert "729" in text and "4 Partial" in text, rel
    assert "batches 1–110 merged" in read("README.md")
    assert "1,526" in read("README.md")
    assert "3,904 commits" in read("ARCHITECTURE.md")
    assert "450,245" in read("ARCHITECTURE.md")
    index = read("docs/README.md")
    assert "1,040 tracked" in index and "1,035 tracked" in index
    assert "| `docs/planning/` | 1,011 |" in index
    assert "924 → 929" in index
    assert "918 → 924" in index
    links = read("docs/planning/ALL_GIVEN_LINKS.md")
    nums = [int(n) for n in re.findall(r"^\|\s*(\d+)\s*\|",
                                       links, re.M)]
    assert nums == list(range(1, 123))
    assert "count stays 122" in links
    assert "96ac47f66" in links
    assert "batches 19–125" in links
    rows = json.loads(read(
        "docs/planning/FEATURE_TRACEABILITY.json"))
    assert Counter(r["observed_status"] for r in rows) == {
        "Implemented": 729, "Partially implemented": 4}
