"""Code-behaviour cluster (SG-0246/0248/0249/0260/0262).

* SG-0246 — complete-file generation: the deterministic completeness
  assessor (parses + no truncation/placeholder marker) and the
  code-document save returning it (saved verbatim, warned not blocked).
* SG-0248 — multi-file project understanding: the realistic fixture
  project (Python package + JS app, 13 files) proves indexing,
  cross-file edges, cross-file resolution, multi-file impact,
  find_code ranking, freshness, and Knowledge surfacing.
* SG-0260 — context gathering before making code changes: the
  executor gathers graph context for mutating targets BEFORE the
  group executes and prefixes it onto the mutating result.
* SG-0262 — awareness of project structure and dependencies, per
  ecosystem: Python and JS/TS refresh + impact on the same fixture,
  with the coverage table recorded in ARCHITECTURE.md.

Live-model slices are never claimed from these tests — the provider
is never invoked; the assertions are about deterministic behaviour
on fixtures. The browser checks in tests/e2e/verify_app_smoke.py
(--code-completeness-only, --file-links-only) cover the UI surfaces.
"""
from __future__ import annotations

import asyncio
import os
import shutil
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import sys

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend import code_graph  # noqa: E402
from backend.code_graph_queries import (  # noqa: E402
    affected,
    find_code,
    format_edit_context,
    gather_edit_context,
    gather_edit_context_for_root,
    impact_analysis,
)
from backend.response_intelligence.completeness import (  # noqa: E402
    assess_code_completeness,
)
from backend.tools.executor import ToolExecutor  # noqa: E402
from backend.tools.registry import registry  # noqa: E402
from backend.tools.schemas import ToolCall, ToolDefinition  # noqa: E402

FIXTURE = _ROOT / "tests" / "fixtures" / "code_graph_project"


def _fixture_root(tmp_path, monkeypatch):
    """A writable copy of the fixture project (never mutate the fixture)."""
    root = tmp_path / "code_graph_project"
    shutil.copytree(FIXTURE, root)
    code_graph.invalidate_cache(root)
    return root


def _graph(tmp_path, monkeypatch):
    return code_graph.build_graph(_fixture_root(tmp_path, monkeypatch))


# ---------------------------------------------------------------- SG-0246
COMPLETE_PY = "def sample(x):\n    return x + 1\n"
TRUNCATED_PY = "def sample(x):\n    return x +\n"
STUB_PY = "def sample():\n    ...\n"
COMPLETE_JS = "export function sample(x) {\n  return x + 1;\n}\n"
TRUNCATED_JS = "export function sample(x) {\n  return x +\n"


@pytest.mark.parametrize("content,language,complete", [
    (COMPLETE_PY, "python", True),
    (TRUNCATED_PY, "python", False),
    (STUB_PY, "python", False),
    ("def f():\n    # TODO: implement this\n    pass\n", "python", False),
    ("def f():\n    raise NotImplementedError\n", "python", False),
    ("def f():\n    return 1\n# ... rest of the file\n", "python", False),
    ("x = ...\ndef f():\n    return 1\n", "python", True),
    ("def f():\n    pass\n", "python", True),
    ("# TODO: handle edge cases\ndef f():\n    return 1\n", "python", True),
    (COMPLETE_JS, "javascript", True),
    (TRUNCATED_JS, "javascript", False),
    ("function f() {\n  // TODO: implement\n}\n", "javascript", False),
    ("function f() {\n  throw new Error(\"not implemented\");\n}\n", "javascript", False),
    ("function f() {\n  return \"}\";\n}\n", "javascript", True),
    ("", "python", False),
    ("line one\n<snip>\n", "", False),
    ("hello world\n", "", True),
])
def test_assess_code_completeness_matrix(content, language, complete):
    result = assess_code_completeness(content, language)
    assert result["complete"] is complete, result
    if complete:
        assert result["issues"] == []
    else:
        assert result["issues"], "an incomplete file must name its issues"


def test_assess_code_completeness_names_the_issue():
    assert any("does not parse" in i for i in
               assess_code_completeness(TRUNCATED_PY, "python")["issues"])
    assert any("unbalanced" in i for i in
               assess_code_completeness(TRUNCATED_JS, "javascript")["issues"])
    assert any("stub" in i for i in
               assess_code_completeness(STUB_PY, "python")["issues"])


def test_code_document_save_returns_completeness_and_saves_verbatim(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/test.db")
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    client = TestClient(create_app())
    creds = {"username": "cb_user", "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post(
        "/api/auth/login", json=creds).json()
    headers = {"Authorization": f"Bearer {data['access_token']}",
               "X-CSRF-Token": data["csrf_token"]}
    chat = client.post("/api/chats", headers=headers,
                       json={"model": "openai::gpt-4o-mini"}).json()
    added = client.post(f"/api/chats/{chat['id']}/messages", headers=headers,
                        json={"messages": [
                            {"role": "user", "content": "Show a sample."},
                            {"role": "assistant", "content": "Here it is."},
                        ]})
    _, reply_id = added.json()["message_ids"]
    path = f"/api/chats/{chat['id']}/messages/{reply_id}/code-document"

    good = client.post(path, headers=headers, json={
        "language": "python", "content": COMPLETE_PY})
    assert good.status_code == 200, good.text
    assert good.json()["completeness"] == {"complete": True, "issues": []}
    saved = client.get(f"/api/artifacts/{good.json()['id']}",
                       headers=headers).json()
    assert saved["content"] == COMPLETE_PY

    bad = client.post(path, headers=headers, json={
        "language": "python", "content": TRUNCATED_PY})
    assert bad.status_code == 200, bad.text
    completeness = bad.json()["completeness"]
    assert completeness["complete"] is False
    assert any("does not parse" in i for i in completeness["issues"])
    # Saved verbatim, never blocked or silently fixed.
    saved_bad = client.get(f"/api/artifacts/{bad.json()['id']}",
                           headers=headers).json()
    assert saved_bad["content"] == TRUNCATED_PY


# ---------------------------------------------------------------- SG-0248
def test_fixture_project_indexes_every_file_per_language(tmp_path, monkeypatch):
    graph = _graph(tmp_path, monkeypatch)
    assert graph["files"] == 13
    assert graph["stats"]["languages"] == {"python": 8, "javascript": 5}
    rels = {n["path"] for n in graph["file_nodes"]}
    assert "app/core.py" in rels and "web/utils.js" in rels
    assert "web/types.ts" in rels and "tests/test_core.py" in rels


def test_cross_file_calls_resolve_with_confidence(tmp_path, monkeypatch):
    graph = _graph(tmp_path, monkeypatch)
    calls = {(e["from"], e["to"], e["confidence"]) for e in graph["edges"]
             if e["type"] == "calls"}
    # Same-file: EXTRACTED. Cross-file, unique name: INFERRED.
    assert ("app/core.py#compute", "app/core.py#helper", "EXTRACTED") in calls
    assert ("app/services.py#serve", "app/core.py#compute", "INFERRED") in calls
    assert ("app/main.py#main", "app/services.py#serve", "INFERRED") in calls
    assert ("tests/test_core.py#test_compute", "app/core.py#compute", "INFERRED") in calls
    assert ("web/api.js#fetchTotal", "web/utils.js#formatPrice", "INFERRED") in calls
    assert ("web/components.js#renderTotal", "web/api.js#fetchTotal", "INFERRED") in calls
    assert ("file:web/main.js#<module>", "web/components.js#renderTotal", "INFERRED") in calls
    # Imports resolve to files in both ecosystems (JS relative imports
    # carry their extension — "./utils.js" must resolve, not dangle).
    imports = {(e["from"], e["to"]) for e in graph["edges"] if e["type"] == "imports"}
    assert ("file:web/api.js", "file:web/utils.js") in imports
    assert ("file:app/services.py", "file:app/core.py") in imports


def test_ambiguous_calls_are_dropped_never_guessed(tmp_path, monkeypatch):
    graph = _graph(tmp_path, monkeypatch)
    # helper() is defined twice (core + handlers): cross-file calls
    # to it are ambiguous and dropped + counted.
    assert graph["stats"]["dropped_ambiguous"] == 2
    calls = {(e["from"], e["to"]) for e in graph["edges"] if e["type"] == "calls"}
    assert ("app/services.py#report", "app/core.py#helper") not in calls
    assert ("tests/test_core.py#test_helper", "app/core.py#helper") not in calls
    dropped = graph["stats"]["dropped"]
    assert any(d["callee"] == "helper" and d["reason"] == "ambiguous"
               for d in dropped)


def test_cross_file_symbol_resolution(tmp_path, monkeypatch):
    graph = _graph(tmp_path, monkeypatch)
    sid, cands = code_graph.resolve_symbol("compute", graph)
    assert sid == "app/core.py#compute" and cands is None
    sid, cands = code_graph.resolve_symbol("formatPrice", graph)
    assert sid == "web/utils.js#formatPrice" and cands is None
    # Ambiguous: candidates are returned, never a silent first pick.
    sid, cands = code_graph.resolve_symbol("helper", graph)
    assert sid is None
    assert cands == ["app/core.py#helper", "app/handlers.py#helper"]
    assert code_graph.resolve_symbol("no_such_symbol_xyz", graph) == (None, None)


def test_multi_file_impact_analysis(tmp_path, monkeypatch):
    graph = _graph(tmp_path, monkeypatch)
    impact = impact_analysis(graph, "compute")
    assert impact["caller_count"] == 4
    assert impact["files_touched"] == [
        "app/core.py", "app/main.py", "app/services.py", "tests/test_core.py"]
    assert "4 files" in impact["risk_note"]
    aff = affected(graph, "formatPrice")
    assert aff["caller_count"] == 3
    assert aff["importers_of_defining_file"] == ["file:web/api.js"]
    # The shared JS util's blast radius crosses files too.
    assert set(aff["callers_transitive"]) == {
        "web/api.js#fetchTotal", "web/components.js#renderTotal",
        "web/components.js#Widget.mount"}


def test_find_code_ranks_the_right_symbol_first(tmp_path, monkeypatch):
    graph = _graph(tmp_path, monkeypatch)
    results = find_code(graph, "formatPrice")["results"]
    assert results and results[0]["symbol"] == "web/utils.js#formatPrice"
    results = find_code(graph, "compute")["results"]
    assert results and results[0]["symbol"] == "app/core.py#compute"
    # Evidence is honest about what was not searched.
    assert find_code(graph, "compute")["evidence"]["limitations"][
        "dropped_ambiguous_calls"] == 2


def test_freshness_rebuild_updates_impact(tmp_path, monkeypatch):
    root = _fixture_root(tmp_path, monkeypatch)
    graph = code_graph.build_graph(root)
    assert impact_analysis(graph, "compute")["caller_count"] == 4
    # A different-length edit: the probe is stat-based (size+mtime).
    (root / "app" / "services.py").write_text(
        '"""Service layer: uses core helpers."""\n\n'
        "from app.core import compute, helper\n\n\n"
        "def serve():\n    return compute(111111)\n\n\n"
        "def report():\n    return helper()\n", encoding="utf-8")
    drift = code_graph.check_freshness(root, graph)
    assert drift["fresh"] is False
    assert drift["changed"] == ["app/services.py"]
    rebuilt = code_graph.build_graph(root)
    assert impact_analysis(rebuilt, "compute")["caller_count"] == 4
    assert code_graph.check_freshness(root, rebuilt)["fresh"] is True


def test_knowledge_surfaces_the_fixture_graph(tmp_path, monkeypatch):
    from backend.research.code_memory import (
        change_impact,
        detect_hubs,
        surprising_links,
    )

    graph = _graph(tmp_path, monkeypatch)
    impact = change_impact("compute", graph)
    assert impact["found"] is True
    assert len(impact["callers"]) == 4
    assert impact["tests"] == ["tests/test_core.py"]
    assert set(impact["layers"]) == {"app", "tests"}
    hubs = detect_hubs(graph)
    assert hubs and hubs[0]["symbol"] == "app/core.py#compute"
    assert hubs[0]["incoming_calls"] == 4
    links = surprising_links(graph)
    assert links and all(link["from_layer"] != link["to_layer"]
                         for link in links)


# ---------------------------------------------------------------- SG-0260
def test_gather_edit_context_covers_outline_imports_callers(tmp_path, monkeypatch):
    graph = _graph(tmp_path, monkeypatch)
    ctx = gather_edit_context(graph, ["app/core.py", "web/utils.js", "nope.py"])
    core = ctx["files"]["app/core.py"]
    assert core["found"] is True
    assert [s["name"] for s in core["symbols"]] == [
        "helper", "compute", "Engine", "run"]
    assert core["symbol_count"] == 4 and core["symbols_capped"] is False
    assert core["importers"] == [
        "app/main.py", "app/services.py", "tests/test_core.py"]
    assert core["caller_files"] == [
        "app/core.py", "app/main.py", "app/services.py", "tests/test_core.py"]
    js = ctx["files"]["web/utils.js"]
    assert [s["name"] for s in js["symbols"]] == ["formatPrice", "greet"]
    assert js["importers"] == ["web/api.js"]
    assert js["caller_files"] == ["web/api.js"]
    assert ctx["files"]["nope.py"]["found"] is False
    text = format_edit_context(ctx)
    assert "Context gathered before this edit" in text
    assert "app/core.py: 4 symbol(s) (helper, compute, Engine, run)" in text
    assert "nope.py: Not in the code graph" in text


def test_gather_edit_context_for_root_reports_freshness(tmp_path, monkeypatch):
    root = _fixture_root(tmp_path, monkeypatch)
    ctx = gather_edit_context_for_root(root, ["app/core.py"])
    assert ctx["fresh"] is True
    assert ctx["files"]["app/core.py"]["found"] is True
    assert "STALE" not in format_edit_context(ctx)


def _cb_write_tool(record):
    async def handler(path, content=""):
        record.append(("write", path))
        return {"ok": True, "path": path}

    return ToolDefinition(
        name="cb_write",
        description="test mutating tool",
        parameters={"type": "object", "properties": {
            "path": {"type": "string"}, "content": {"type": "string"}}},
        handler=handler,
    )


def _cb_read_tool(record):
    async def handler(path):
        record.append(("read", path))
        return {"ok": True, "path": path}

    return ToolDefinition(
        name="cb_read",
        description="test read-only tool",
        parameters={"type": "object", "properties": {
            "path": {"type": "string"}}},
        handler=handler,
    )


@pytest.fixture
def cb_tools(monkeypatch):
    """Temp tools + the mutating set pointed at them (production set untouched)."""
    # NB: `import backend.tools.executor as m` binds the shared
    # ToolExecutor INSTANCE, not the module — backend/tools/__init__.py
    # imports the instance under the name `executor`, shadowing the
    # submodule attribute. importlib returns the real module.
    import importlib

    executor_module = importlib.import_module("backend.tools.executor")
    record: list = []
    tools = [_cb_write_tool(record), _cb_read_tool(record)]
    for tool in tools:
        registry.register(tool)
    monkeypatch.setattr(executor_module, "_MUTATING_FILE_TOOLS",
                        frozenset({"cb_write"}))
    yield record
    for tool in tools:
        registry.unregister(tool.name)


def test_execute_planned_gathers_context_before_the_write(cb_tools, monkeypatch):
    """Gather runs before the write handler; the write result carries it."""
    import backend.code_graph_queries as cgq

    record = cb_tools
    canned = {"files": {"app/core.py": {
        "path": "app/core.py", "found": True, "symbols": [
            {"name": "compute", "kind": "function", "line": 9,
             "signature": "compute(x)"}],
        "symbol_count": 1, "symbols_capped": False, "imports": [],
        "importers": ["app/services.py"], "caller_files": ["app/services.py"],
        "caller_files_capped": False}}, "fresh": True}

    def fake_gather(root, paths):
        record.append(("gather", paths[0] if paths else None))
        assert paths == ["app/core.py"]
        return canned

    monkeypatch.setattr(cgq, "gather_edit_context_for_root", fake_gather)
    executor = ToolExecutor(retry_backoff_base=0)

    async def run():
        return await executor.execute_planned([
            ToolCall(id="w1", name="cb_write",
                     arguments={"path": "app/core.py", "content": "x = 1\n"}),
        ])

    results = asyncio.run(run())
    assert [r.tool_call_id for r in results] == ["w1"]
    assert results[0].success
    # The gather ran strictly before the write handler (one shared order).
    assert record == [("gather", "app/core.py"), ("write", "app/core.py")]
    assert results[0].content.startswith(
        "Context gathered before this edit (code graph):")
    assert "compute" in results[0].content
    assert "app/services.py" in results[0].content
    assert results[0].data["context_gathered"] == canned


def test_execute_planned_gathers_nothing_without_mutation(cb_tools, monkeypatch):
    import backend.code_graph_queries as cgq

    calls: list = []
    monkeypatch.setattr(
        cgq, "gather_edit_context_for_root",
        lambda _root, paths: calls.append(paths) or {"files": {}, "fresh": True})
    executor = ToolExecutor(retry_backoff_base=0)

    async def run():
        return await executor.execute_planned([
            ToolCall(id="r1", name="cb_read", arguments={"path": "app/core.py"}),
        ])

    results = asyncio.run(run())
    assert calls == []
    assert results[0].success
    assert not results[0].content.startswith("Context gathered")
    assert results[0].data is None or "context_gathered" not in (results[0].data or {})


def test_execute_planned_graph_failure_still_writes(cb_tools, monkeypatch):
    """A graph failure degrades to a note — the edit still runs."""
    import backend.code_graph_queries as cgq

    def failing_gather(root, paths):
        raise RuntimeError("graph exploded")

    monkeypatch.setattr(cgq, "gather_edit_context_for_root", failing_gather)
    executor = ToolExecutor(retry_backoff_base=0)

    async def run():
        return await executor.execute_planned([
            ToolCall(id="w1", name="cb_write",
                     arguments={"path": "app/core.py", "content": "x = 1\n"}),
        ])

    results = asyncio.run(run())
    assert results[0].success
    assert "Context gathering failed (graph exploded)" in results[0].content
    assert cb_tools == [("write", "app/core.py")]


def test_execute_planned_real_gather_over_tmp_workspace(tmp_path, monkeypatch):
    """The real gather runs against a tmp workspace and names real symbols."""
    from backend.config import settings

    root = _fixture_root(tmp_path, monkeypatch)
    monkeypatch.setattr(settings, "WORKSPACE_ROOT", root)
    record: list = []
    tool = _cb_write_tool(record)
    registry.register(tool)
    # NB: see cb_tools — importlib, not `import ... as`, for the
    # shadowed submodule.
    import importlib

    executor_module = importlib.import_module("backend.tools.executor")
    monkeypatch.setattr(executor_module, "_MUTATING_FILE_TOOLS",
                        frozenset({"cb_write"}))
    executor = ToolExecutor(retry_backoff_base=0)
    try:
        async def run():
            return await executor.execute_planned([
                ToolCall(id="w1", name="cb_write",
                         arguments={"path": "web/utils.js",
                                    "content": "// edited\n"}),
            ])

        results = asyncio.run(run())
    finally:
        registry.unregister(tool.name)
    assert results[0].success
    assert "web/utils.js: 2 symbol(s) (formatPrice, greet)" in results[0].content
    assert "imported by web/api.js" in results[0].content
    assert results[0].data["context_gathered"]["fresh"] is True


# ---------------------------------------------------------------- SG-0262
def _refresh_after_edit(tmp_path, monkeypatch, rel, new_text):
    from backend.research.code_memory import change_impact, refresh_if_stale

    root = _fixture_root(tmp_path, monkeypatch)
    first = refresh_if_stale(root)
    assert first["rebuilt"] is True
    assert refresh_if_stale(root)["stale"] is False
    (root / rel).write_text(new_text, encoding="utf-8")
    third = refresh_if_stale(root)
    assert third["stale"] is True and third["rebuilt"] is True
    assert rel in third["changed_files"]
    return root, change_impact


def test_python_ecosystem_refresh_and_impact(tmp_path, monkeypatch):
    root, change_impact = _refresh_after_edit(
        tmp_path, monkeypatch, "app/core.py",
        '"""Core helpers."""\n\n\ndef helper():\n    return 1111111\n\n\n'
        "def compute(x):\n    return helper() + x\n\n\n"
        "class Engine:\n    def run(self, x):\n        return compute(x)\n")
    graph = code_graph.build_graph(root)
    assert graph["stats"]["languages"]["python"] == 8
    impact = change_impact("compute", graph)
    assert impact["found"] is True and len(impact["callers"]) == 4
    assert impact["tests"] == ["tests/test_core.py"]


def test_javascript_ecosystem_refresh_and_impact(tmp_path, monkeypatch):
    root, change_impact = _refresh_after_edit(
        tmp_path, monkeypatch, "web/utils.js",
        "// Shared formatting helpers.\n"
        "export function formatPrice(value) {\n"
        "  return `$${value.toFixed(2)} (updated)`;\n}\n\n"
        "export const greet = (name) => `Hello, ${name}`;\n")
    graph = code_graph.build_graph(root)
    assert graph["stats"]["languages"]["javascript"] == 5
    impact = change_impact("formatPrice", graph)
    assert impact["found"] is True
    assert impact["callers"] == ["web/api.js#fetchTotal"]
    assert impact["layers"] == ["web"]


def test_typescript_types_index_without_members_or_calls(tmp_path, monkeypatch):
    graph = _graph(tmp_path, monkeypatch)
    config = graph["symbols"]["web/types.ts#Config"]
    assert config["kind"] == "type"
    mode = graph["symbols"]["web/types.ts#Mode"]
    assert mode["kind"] == "type"
    assert not [e for e in graph["edges"]
                if e["type"] == "calls" and e["file"] == "web/types.ts"]
