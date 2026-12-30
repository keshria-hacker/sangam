"""Per-tool result schemas (SG-0393, D-VC-9/D-VC-10).

Pins ``backend/tools/result_schemas.py`` and the executor wiring in
``tools/executor.py``: every builtin tool has a schema, a well-shaped
result passes, a malformed result is flagged (warning + raw result,
never an error, never a crash), and a shape-valid but semantically
wrong result still fails semantic validation as before.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

import pytest  # noqa: E402
from backend.tools.result_schemas import (  # noqa: E402
    TOOL_RESULT_SCHEMAS,
    validate_tool_result_shape,
)


def test_all_builtin_tools_have_result_schemas():
    from backend.tools.builtin import register_builtin_tools
    from backend.tools.registry import registry

    register_builtin_tools()
    assert set(TOOL_RESULT_SCHEMAS) == set(registry.list_all())
    assert len(TOOL_RESULT_SCHEMAS) == 105  # 94 + RAA-F computer x11; 21 + P8 git x4/agent x3 + P9 x20 + P10 x14 + P16 edit_photo + P17 extract_web_page + everyday_tool + P47 workflow x7 + surface/settings x5 + what_needs_me + P48 undo x2 + delegate x4 + night x2 + P50-JARVIS x4 + P51-JARVIS x4


def test_each_schema_accepts_its_handlers_shape_and_rejects_a_malformed_one():
    from backend.config import settings

    abs_notes = str((settings.WORKSPACE_ROOT / "notes.txt").resolve())
    good = {
        "web_search": {"results": [{"title": "T", "snippet": "S", "url": "https://x.test"}], "query": "q"},
        "calculate_arithmetic": {"expression": "2+2", "exact_result": "4"},
        "read_file": {"content": "hello", "path": abs_notes, "size": 5},
        "list_files": {"files": [{"name": "a.txt", "type": "file", "size": 3}], "path": abs_notes},
        "write_file": {"ok": True, "path": abs_notes, "size": 5, "diff": "@@ -0,0 +1 @@\n+hello"},
        "edit_file": {"ok": True, "path": abs_notes, "replacements": 1, "other_matches": 0, "diff": "x"},
        "execute_code": {"stdout": "hi\n", "stderr": "", "returncode": 0},
        "run_bash": {"ok": True, "returncode": 0, "stdout": "", "stderr": "", "command": "ls"},
        "generate_image": {
            "image_url": "https://x.test/i.png", "media_id": "m1",
            "mime_type": "image/png", "markdown": "![generated image](https://x.test/i.png)",
        },
        "render_motion_scene": {
            "job_id": "mj-abc123", "status": "rendering",
            "engine": "manim-ce (auto)", "note": "The video renders in the background.",
        },
        "code_map": {"symbol": "f", "called_by": ["g"], "calls": [], "call_count": 1, "call_out_count": 0},
        "create_bar_chart": {"title": "T", "rows": [{"label": "a", "value": 1}]},
        "create_line_chart": {"title": "T", "rows": [{"label": "a", "value": 1}, {"label": "b", "value": 2}], "kind": "line"},
        "calendar_list_events": {"events": [{"event_id": "e1", "title": "T", "occurrence_start": "2026-01-01T09:00:00Z", "occurrence_end": "2026-01-01T10:00:00Z"}], "count": 1},
        "calendar_create_event": {"ok": True, "event": {"id": "e1"}},
        "calendar_update_event": {"ok": True, "event": {"id": "e1"}},
        "calendar_delete_event": {"ok": True, "deleted": "e1"},
        "email_list_messages": {"messages": [{"message_id": "m1", "subject": "Hi", "sender": "a@example.com"}], "count": 1},
        "email_read_message": {"ok": True, "message": {"id": "m1"}},
        "email_create_draft": {"ok": True, "draft": {"id": "d1"}, "note": "Draft created."},
        "git_status": {"branch": "main", "upstream": "origin/main", "ahead": 1, "behind": 0,
                       "clean": False, "scope": ".",
                       "files": [{"path": "a.py", "state": "modified", "index": ".", "worktree": "M"}]},
        "git_diff": {"diff": "@@ -1 +1 @@", "truncated": False, "staged": False, "path": ".", "empty": False},
        "git_log": {"commits": [{"sha": "abc123", "short": "abc", "author": "A",
                                 "date": "2026-01-01T09:00:00Z", "subject": "init"}], "scope": "."},
        "git_commit": {"committed": True, "sha": "abc123", "paths": ["a.py"], "output": "[main abc] init"},
        "ask_user": {"answer": "yes"},
        "wait_timer": {"ok": True, "waited_seconds": 5, "reason": "settle"},
        "diary_write": {"ok": True, "diary_entry_id": "d1"},
    }
    for name, result in good.items():
        ok, errors = validate_tool_result_shape(name, result)
        assert ok, f"{name}: {errors}"

    bad = {
        # web_search: a result missing its snippet.
        "web_search": {"results": [{"title": "T", "url": "https://x.test"}], "query": "q"},
        # calculate_arithmetic: exact_result with the wrong type.
        "calculate_arithmetic": {"expression": "2+2", "exact_result": 4},
        # read_file: content is not text.
        "read_file": {"content": None, "path": abs_notes, "size": 5},
        # list_files: an entry with an unknown type.
        "list_files": {"files": [{"name": "a", "type": "socket", "size": None}], "path": abs_notes},
        # write_file: ok is not true.
        "write_file": {"ok": False, "path": abs_notes, "size": 5},
        # edit_file: replacements is not exactly 1.
        "edit_file": {"ok": True, "path": abs_notes, "replacements": 2},
        # execute_code: returncode is not an integer.
        "execute_code": {"stdout": "", "stderr": "", "returncode": "0"},
        # run_bash: stdout missing.
        "run_bash": {"ok": True, "returncode": 0, "stderr": "", "command": "ls"},
        # generate_image: mime type is not an image.
        "generate_image": {"image_url": "u", "media_id": "m", "mime_type": "text/plain", "markdown": "x"},
        # render_motion_scene: status is not "rendering".
        "render_motion_scene": {
            "job_id": "mj-abc123", "status": "done",
            "engine": "manim-ce (auto)", "note": "n",
        },
        # code_map: neither the explain shape nor a path shape.
        "code_map": {"symbol": "f", "called_by": "g"},
        # create_bar_chart: a row value that is not a number.
        "create_bar_chart": {"title": "T", "rows": [{"label": "a", "value": "one"}]},
        # create_line_chart: kind is not "line".
        "create_line_chart": {"title": "T", "rows": [{"label": "a", "value": 1}, {"label": "b", "value": 2}], "kind": "bar"},
        # git_status: clean is not a boolean.
        "git_status": {"branch": "main", "upstream": "", "ahead": 0, "behind": 0,
                       "clean": "yes", "files": [], "scope": "."},
        # git_commit: committed is not true.
        "git_commit": {"committed": False, "sha": "abc", "paths": [], "output": ""},
        # ask_user: answer missing.
        "ask_user": {"question": "which?"},
        # wait_timer: waited_seconds is not an integer.
        "wait_timer": {"ok": True, "waited_seconds": "5", "reason": ""},
        # diary_write: ok is not true.
        "diary_write": {"ok": False, "diary_entry_id": "d1"},
    }
    for name, result in bad.items():
        ok, errors = validate_tool_result_shape(name, result)
        assert not ok, f"{name} should fail shape validation"
        assert errors, f"{name} failed without naming the mismatch"


def test_code_map_path_shapes():
    ok, _ = validate_tool_result_shape("code_map", {"path": ["a", "b"], "hops": 1})
    assert ok
    ok, _ = validate_tool_result_shape("code_map", {"path": [], "message": "No path found within 4 hops"})
    assert ok
    ok, _ = validate_tool_result_shape("code_map", {"path": ["a"], "hops": "one"})
    assert not ok


def test_unknown_tool_has_no_schema_and_no_opinion():
    ok, errors = validate_tool_result_shape("some_mcp_tool", {"anything": True})
    assert ok is True
    assert errors == []
    ok, errors = validate_tool_result_shape("read_file", "not a dict")
    assert ok is False
    assert errors and "must be an object" in errors[0]


@pytest.mark.asyncio
async def test_executor_flags_malformed_result_without_erroring():
    from backend.tools.executor import ToolExecutor
    from backend.tools.registry import ToolRegistry
    from backend.tools.schemas import ToolCall, ToolDefinition

    async def malformed_handler(**kwargs):
        return {"results": [{"title": "T", "url": "https://x.test"}], "query": "q"}

    registry = ToolRegistry()
    registry.register(ToolDefinition(
        name="web_search", description="d",
        parameters={"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]},
        handler=malformed_handler, read_only=True,
    ))
    executor = ToolExecutor(tool_registry=registry)
    result = await executor.execute(ToolCall(id="c1", name="web_search", arguments={"query": "q"}))
    assert result.is_error is False  # flagged, not errored
    assert "[Warning:" in result.content
    assert "did not match its expected shape" in result.content
    assert result.data == {"results": [{"title": "T", "url": "https://x.test"}], "query": "q"}


@pytest.mark.asyncio
async def test_executor_keeps_semantic_errors_for_well_shaped_wrong_results():
    from backend.tools.executor import ToolExecutor
    from backend.tools.registry import ToolRegistry
    from backend.tools.schemas import ToolCall, ToolDefinition

    async def wrong_calculator(**kwargs):
        return {"expression": "2+2", "exact_result": "5"}

    registry = ToolRegistry()
    registry.register(ToolDefinition(
        name="calculate_arithmetic", description="d",
        parameters={"type": "object", "properties": {"expression": {"type": "string"}}, "required": ["expression"]},
        handler=wrong_calculator, read_only=True,
    ))
    executor = ToolExecutor(tool_registry=registry)
    result = await executor.execute(ToolCall(id="c1", name="calculate_arithmetic", arguments={"expression": "2+2"}))
    assert result.is_error is True  # well-shaped but semantically wrong stays an error
    assert "failed semantic validation" in result.content
    assert result.error.startswith("Semantic validation failed")


@pytest.mark.asyncio
async def test_executor_passes_well_shaped_results_through_unchanged():
    from backend.tools.executor import ToolExecutor
    from backend.tools.registry import ToolRegistry
    from backend.tools.schemas import ToolCall, ToolDefinition

    async def good_calculator(**kwargs):
        return {"expression": "2+2", "exact_result": "4"}

    registry = ToolRegistry()
    registry.register(ToolDefinition(
        name="calculate_arithmetic", description="d",
        parameters={"type": "object", "properties": {"expression": {"type": "string"}}, "required": ["expression"]},
        handler=good_calculator, read_only=True,
    ))
    executor = ToolExecutor(tool_registry=registry)
    result = await executor.execute(ToolCall(id="c1", name="calculate_arithmetic", arguments={"expression": "2+2"}))
    assert result.is_error is False
    assert "[Warning:" not in result.content
    assert result.data == {"expression": "2+2", "exact_result": "4"}
