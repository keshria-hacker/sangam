"""Round AA seam judge fixes.

F1 (REJECT): RAA-B pre-approval validation checked the RAW model
arguments, breaking the executor's P10 repair-then-validate order —
repairable weak-model shapes (``{"count": "5"}``, ``flag: "false"``,
enum spelling, single value for a list, invented extra key, null
optional) that previously executed were refused before approval and
counted toward the error storm. Repair first, validate the repaired
shape, and let policy/approval/preview judge that same shape. The
enum error echo is bounded and scrubbed.

Judge defers, same commit: wrong-shape booleans in knowledge routes
(``approved``/``allow_local``/``include_external``/``use_browser``,
watched-folder ``enabled``, extract ``save`` — ``"false"`` is truthy,
so each did the opposite of what was asked, including bypassing the
crawl approval and the local-address guard) refuse plainly; MCP
``display_text`` gets a total cap and URI credentials are scrubbed.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _resp(calls=None, text=""):
    tc = [{"id": f"c{i}", "type": "function",
           "function": {"name": n, "arguments": json.dumps(a)}}
          for i, (n, a) in enumerate(calls or [])]
    return {"choices": [{"message": {"content": text, "tool_calls": tc},
                         "finish_reason": "tool_calls" if tc else "stop"}],
            "usage": None}


class _Script:
    def __init__(self, seq):
        self.seq = list(seq)

    async def complete_with_tools(self, model, messages, tools):
        return self.seq.pop(0) if self.seq else _resp(text="final")


async def _collect(run):
    from backend.code_agent import resolve_approval

    steps = []
    async for step in run:
        steps.append(step)
        if step.kind == "approval_needed":
            assert resolve_approval(step.approval_id, True)
    return steps


def _run(tmp_path, monkeypatch, seq, **kw):
    from backend.code_agent import run_agent
    from backend.config import settings

    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path)
    return asyncio.run(_collect(run_agent(
        "task", "mock::x", None, provider_adapter=_Script(seq),
        max_tools_per_turn=0, **kw)))


# --- F1: repairable arguments execute, approval sees repaired shape ------

def test_repairable_args_execute_without_validation_refusal(
        tmp_path, monkeypatch):
    from backend.tools.registry import registry
    from backend.tools.schemas import ToolDefinition

    received = {}

    async def handler(count=None, flag=None, mode=None, tags=None,
                      note=None):
        received.update(count=count, flag=flag, mode=mode, tags=tags,
                        note=note)
        return {"ok": True, "count": count}

    registry.register(ToolDefinition(
        name="raa_seam_probe",
        description="probe",
        parameters={"type": "object", "properties": {
            "count": {"type": "integer"},
            "flag": {"type": "boolean"},
            "mode": {"type": "string",
                     "enum": ["in_progress", "done"]},
            "tags": {"type": "array", "items": {"type": "string"}},
            "note": {"type": "string"}},
            "required": ["count"], "additionalProperties": False},
        handler=handler, category="general", safety_level="caution",
        read_only=False, requires_confirmation=True))
    try:
        steps = _run(tmp_path, monkeypatch, [
            _resp([("raa_seam_probe", {
                "count": "5",            # string integer
                "flag": "false",         # string boolean
                "mode": "In Progress",   # enum spelling
                "tags": "urgent",        # single value, list wanted
                "note": None,            # null optional
                "invented": True,        # extra key, dropped
            })]),
            _resp(text="Done."),
        ], tool_names=["raa_seam_probe"])
    finally:
        registry.unregister("raa_seam_probe")

    contents = [s.content for s in steps]
    assert not any("wrong details" in c for c in contents), contents
    # The approval card judged the repaired shape, not the raw one.
    approvals = [s for s in steps if s.kind == "approval_needed"]
    assert len(approvals) == 1, contents
    assert approvals[0].tool_args == {
        "count": 5, "flag": False, "mode": "in_progress",
        "tags": ["urgent"]}, approvals[0].tool_args
    # And the handler executed with exactly that shape.
    assert received == {"count": 5, "flag": False,
                        "mode": "in_progress", "tags": ["urgent"],
                        "note": None}, received
    assert any(s.kind == "answer" for s in steps)


def test_write_preview_and_approval_use_repaired_args(tmp_path, monkeypatch):
    steps = _run(tmp_path, monkeypatch, [
        _resp([("write_file", {"path": "b.txt", "content": "hello seam",
                                "bogus_extra": 1})]),
        _resp(text="Written."),
    ])
    contents = [s.content for s in steps]
    assert not any("wrong details" in c for c in contents), contents
    approvals = [s for s in steps if s.kind == "approval_needed"]
    assert len(approvals) == 1, contents
    assert approvals[0].tool_args == {"path": "b.txt",
                                      "content": "hello seam"}
    assert approvals[0].file_change
    assert "hello seam" in approvals[0].file_change["diff"]
    assert (tmp_path / "b.txt").read_text(encoding="utf-8") == "hello seam"


def test_enum_error_echo_is_bounded_and_scrubbed():
    from backend.tools.schemas import ToolDefinition, validate_tool_arguments

    definition = ToolDefinition(
        name="probe", description="probe",
        parameters={"type": "object", "properties": {
            "mode": {"type": "string",
                     "enum": [f"option_{i}" for i in range(200)]}},
            "required": ["mode"], "additionalProperties": False})
    secret = "sk-" + "A1b2C3d4" * 8
    valid, error = validate_tool_arguments(
        definition, {"mode": secret + "x" * 5000})
    assert not valid
    assert "not in enum" in error
    assert secret not in error
    assert len(error) < 500, len(error)


# --- defer: MCP display_text total cap + URI credential scrub ------------

def test_mcp_display_text_total_cap_and_uri_scrub():
    from backend.mcp.client import MCPToolResult

    result = MCPToolResult(
        content=[
            {"type": "text",
             "text": "see https://dave:t3xtpass@example.com/x"
                     "?session=sessvalue789"},
            {"type": "resource_link",
             "uri": "https://alice:s3cr3tpass@example.com/f"
                    "?token=tokvalue123&ok=1"},
            {"type": "resource", "resource": {
                "uri": "postgres://bob:hunter2pass@db.internal/app"}},
            {"type": "text", "text": "x" * 30000},
        ],
        structured_content={"url": "https://carol:p4ssw0rd@h.example/"
                                   "?api_key=keyvalue456",
                            "blob": "y" * 30000})
    text = result.display_text
    assert len(text) <= 20000, len(text)
    assert "truncated" in text
    assert "[REDACTED]" in text
    for leaked in ("t3xtpass", "sessvalue789", "s3cr3tpass",
                   "tokvalue123", "hunter2pass",
                   "p4ssw0rd", "keyvalue456"):
        assert leaked not in text, leaked
    # Structured content alone: its URI credentials scrub too.
    small = MCPToolResult(structured_content={
        "url": "https://carol:p4ssw0rd@h.example/?api_key=keyvalue456"})
    assert "p4ssw0rd" not in small.display_text
    assert "keyvalue456" not in small.display_text
    assert "[REDACTED]" in small.display_text


def test_mcp_display_text_short_result_unchanged():
    from backend.mcp.client import MCPToolResult

    result = MCPToolResult(
        content=[{"type": "text", "text": "hello"},
                 {"type": "resource_link",
                  "uri": "https://example.com/report.pdf"}],
        structured_content={"temperature": 21})
    text = result.display_text
    assert "hello" in text
    assert "https://example.com/report.pdf" in text
    assert "21" in text
    assert "truncated" not in text


# --- defer: knowledge wrong-shape booleans refuse plainly ----------------

def _client(tmp_path, monkeypatch):
    import backend.kb_sync  # noqa: F401 — registers watched tables
    import backend.models  # noqa: F401
    import backend.rag as rag_mod
    from backend import memory as memory_mod
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    workspace = tmp_path / "workspace"
    workspace.mkdir(exist_ok=True)
    monkeypatch.setattr(settings, "WORKSPACE_ROOT", workspace)
    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/raa_seam.db")
    monkeypatch.setattr(settings, "UPLOAD_DIR", tmp_path / "uploads")
    monkeypatch.setenv("CHROMA_DB_PATH", str(tmp_path / "chroma"))
    rag_mod._client = None
    rag_mod._collection = None
    memory_mod.reset_memory_for_testing()
    reset_engine_for_testing()

    async def _create():
        async with get_engine().begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create())
    return TestClient(create_app()), workspace


def _auth(client):
    creds = {"username": "raa_seam_user", "password": "StrongPass123!"}
    resp = client.post("/api/auth/register", json=creds)
    assert resp.status_code == 201, resp.text
    data = resp.json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def test_knowledge_wrong_shape_booleans_refuse_before_effect(
        tmp_path, monkeypatch):
    client, workspace = _client(tmp_path, monkeypatch)
    with client:
        h = _auth(client)
        seed = "http://127.0.0.1:9/index.html"
        # approved:"false" is truthy — it must not approve a crawl.
        for payload in (
                {"seed_url": seed, "approved": "false",
                 "allow_local": True},
                {"seed_url": seed, "approved": True,
                 "allow_local": "false"},
                {"seed_url": seed, "approved": True, "allow_local": True,
                 "include_external": "false"},
                {"seed_url": seed, "approved": True, "allow_local": True,
                 "use_browser": "false"}):
            r = client.post("/api/knowledge/crawl", json=payload, headers=h)
            assert r.status_code == 422, (payload, r.text)

        # extract save:"false" must not save (nor even fetch).
        import backend.web_extract as web_extract

        fetched = []

        async def fake_extract(url):
            fetched.append(url)
            return {"url": url, "title": "T", "markdown": "body",
                    "truncated": False}

        monkeypatch.setattr(web_extract, "extract_url", fake_extract)
        r = client.post("/api/knowledge/extract",
                        json={"url": "https://example.com/page",
                              "save": "false"}, headers=h)
        assert r.status_code == 422, r.text
        assert fetched == []

        # Watched-folder enabled:"false" must not switch it back on.
        folder = workspace / "notes"
        folder.mkdir()
        r = client.post("/api/knowledge/watched-folders",
                        json={"path": str(folder), "name": "Notes"},
                        headers=h)
        assert r.status_code == 200, r.text
        source_id = r.json()["source"]["id"]
        r = client.patch(f"/api/knowledge/watched-folders/{source_id}",
                         json={"enabled": False}, headers=h)
        assert r.status_code == 200, r.text
        assert r.json()["source"]["enabled"] is False
        r = client.patch(f"/api/knowledge/watched-folders/{source_id}",
                         json={"enabled": "false"}, headers=h)
        assert r.status_code == 422, r.text
        r = client.get(f"/api/knowledge/watched-folders/{source_id}",
                       headers=h)
        assert r.json()["source"]["enabled"] is False
