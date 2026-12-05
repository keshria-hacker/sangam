"""Semantic validation for the remaining builtin tools (SG-0282).

The response-quality batch (SG-0493) validated calculate_arithmetic,
web_search, read_file and list_files. This file pins the other eight
builtin tools: write_file, edit_file, execute_code, run_bash,
generate_image, code_map, create_bar_chart, create_line_chart. Every
validator gets a good fixture (must pass) and a well-formed-but-wrong
fixture (must fail): envelope typing proves shape, these prove
meaning. A non-zero returncode is legitimate for execute_code /
run_bash — the code ran and failed — so only types are checked there.
"""
from __future__ import annotations

from backend.tools.result_validation import VALIDATORS, validate_tool_result


def test_all_builtin_tools_have_validators():
    assert set(VALIDATORS) == {
        "calculate_arithmetic", "web_search", "read_file", "list_files",
        "write_file", "edit_file", "execute_code", "run_bash",
        "generate_image", "code_map", "create_bar_chart", "create_line_chart",
    }


def test_write_file_good_and_wrong():
    from backend.config import settings

    args = {"path": "notes.txt", "content": "hello"}
    # Path matching resolves against the workspace root: use the
    # absolute form of a workspace-relative path.
    abs_path = str((settings.WORKSPACE_ROOT / "notes.txt").resolve())
    ok, reason = validate_tool_result("write_file", args, {
        "ok": True, "path": abs_path, "size": 5})
    assert ok, reason
    ok, _ = validate_tool_result("write_file", args, {
        "ok": True, "path": abs_path, "size": 4})
    assert not ok  # size does not match the written content
    ok, _ = validate_tool_result("write_file", args, {
        "ok": True, "path": str((settings.WORKSPACE_ROOT / "other.txt").resolve()),
        "size": 5})
    assert not ok  # a different path
    ok, _ = validate_tool_result("write_file", args, {
        "ok": False, "path": abs_path, "size": 5})
    assert not ok  # does not report success
    # A handler echoing the workspace-relative path verbatim is the
    # same path (resolved in workspace terms, not the process CWD).
    ok, reason = validate_tool_result("write_file", args, {
        "ok": True, "path": "notes.txt", "size": 5})
    assert ok, reason


def test_edit_file_good_and_wrong():
    from backend.config import settings

    args = {"path": "main.py", "old_text": "a", "new_text": "b"}
    abs_path = str((settings.WORKSPACE_ROOT / "main.py").resolve())
    ok, reason = validate_tool_result("edit_file", args, {
        "ok": True, "path": abs_path, "replacements": 1, "other_matches": 0})
    assert ok, reason
    ok, _ = validate_tool_result("edit_file", args, {
        "ok": True, "path": abs_path, "replacements": 0, "other_matches": 1})
    assert not ok  # nothing was replaced
    ok, _ = validate_tool_result("edit_file", args, {
        "ok": True,
        "path": str((settings.WORKSPACE_ROOT / "other.py").resolve()),
        "replacements": 1, "other_matches": 0})
    assert not ok  # a different path


def test_execute_code_good_and_wrong():
    args = {"code": "print(1)", "language": "python"}
    ok, reason = validate_tool_result("execute_code", args, {
        "stdout": "1\n", "stderr": "", "returncode": 0})
    assert ok, reason
    # A non-zero returncode is legitimate: the code ran and failed.
    ok, reason = validate_tool_result("execute_code", args, {
        "stdout": "", "stderr": "NameError", "returncode": 1})
    assert ok, reason
    ok, _ = validate_tool_result("execute_code", args, {
        "stdout": "1\n", "stderr": "", "returncode": "0"})
    assert not ok  # returncode must be an int
    ok, _ = validate_tool_result("execute_code", args, {
        "stdout": None, "stderr": "", "returncode": 0})
    assert not ok  # stdout must be text


def test_run_bash_good_and_wrong():
    args = {"command": "ls", "timeout": 60}
    ok, reason = validate_tool_result("run_bash", args, {
        "ok": True, "returncode": 0, "stdout": "a\n", "stderr": "",
        "command": "ls"})
    assert ok, reason
    ok, reason = validate_tool_result("run_bash", args, {
        "ok": False, "returncode": 1, "stdout": "", "stderr": "nope",
        "command": "ls"})
    assert ok, reason  # a failed command is still a valid result
    ok, _ = validate_tool_result("run_bash", args, {
        "ok": True, "returncode": 0, "stdout": "a\n", "stderr": "",
        "command": "pwd"})
    assert not ok  # result is for a different command
    ok, _ = validate_tool_result("run_bash", args, {
        "ok": "yes", "returncode": 0, "stdout": "", "stderr": "",
        "command": "ls"})
    assert not ok  # ok must be a boolean


def test_generate_image_good_and_wrong():
    args = {"prompt": "a cat"}
    good = {
        "image_url": "https://example.com/img.png",
        "media_id": "m1",
        "mime_type": "image/png",
        "markdown": "![generated image](https://example.com/img.png)",
    }
    ok, reason = validate_tool_result("generate_image", args, good)
    assert ok, reason
    bad = dict(good, mime_type="text/plain")
    ok, _ = validate_tool_result("generate_image", args, bad)
    assert not ok  # not an image mime type
    bad = dict(good, markdown="![generated image](https://example.com/other.png)")
    ok, _ = validate_tool_result("generate_image", args, bad)
    assert not ok  # markdown does not embed the returned URL
    bad = dict(good, media_id="")
    ok, _ = validate_tool_result("generate_image", args, bad)
    assert not ok  # no media id


def test_code_map_explain_good_and_wrong():
    args = {"query": "explain", "target": "foo"}
    good = {"symbol": "foo", "called_by": ["bar"], "call_count": 1,
            "calls": ["baz"], "call_out_count": 1}
    ok, reason = validate_tool_result("code_map", args, good)
    assert ok, reason
    bad = dict(good, call_count=2)
    ok, _ = validate_tool_result("code_map", args, bad)
    assert not ok  # count does not match the list
    bad = dict(good, symbol="")
    ok, _ = validate_tool_result("code_map", args, bad)
    assert not ok  # no symbol


def test_code_map_path_good_and_wrong():
    args = {"query": "path", "target": "a -> b"}
    ok, reason = validate_tool_result("code_map", args, {
        "path": ["a", "x", "b"], "hops": 2})
    assert ok, reason
    ok, reason = validate_tool_result("code_map", args, {
        "path": [], "message": "No path found within 4 hops"})
    assert ok, reason
    ok, _ = validate_tool_result("code_map", args, {
        "path": ["a", "x", "b"], "hops": 1})
    assert not ok  # hops do not match the path length
    ok, _ = validate_tool_result("code_map", args, {"path": []})
    assert not ok  # empty path with no message


def test_charts_good_and_wrong():
    rows = [{"label": "Jan", "value": 10}, {"label": "Feb", "value": 20}]
    ok, reason = validate_tool_result(
        "create_bar_chart", {"title": "Sales", "rows": rows},
        {"title": "Sales", "rows": rows})
    assert ok, reason
    ok, reason = validate_tool_result(
        "create_line_chart", {"title": "Temp", "rows": rows},
        {"title": "Temp", "rows": rows, "kind": "line"})
    assert ok, reason
    ok, _ = validate_tool_result(
        "create_line_chart", {"title": "Temp", "rows": rows},
        {"title": "Temp", "rows": rows})
    assert not ok  # a line chart must be marked as one
    bad_rows = [{"label": "Jan", "value": float("nan")}]
    ok, _ = validate_tool_result(
        "create_bar_chart", {"title": "Sales", "rows": bad_rows},
        {"title": "Sales", "rows": bad_rows})
    assert not ok  # non-finite value
    bad_rows = [{"label": "", "value": 10}]
    ok, _ = validate_tool_result(
        "create_bar_chart", {"title": "Sales", "rows": bad_rows},
        {"title": "Sales", "rows": bad_rows})
    assert not ok  # empty label
    ok, _ = validate_tool_result(
        "create_bar_chart", {"title": "Sales", "rows": rows},
        {"title": "Other", "rows": rows})
    assert not ok  # the result is for a different chart title


def test_handler_error_dicts_are_never_validated():
    # A handler error is already an error — validators must not turn
    # it into a second failure, and unknown tools pass through.
    ok, _ = validate_tool_result("write_file", {"path": "x", "content": "y"},
                                 {"error": "Access denied"})
    assert ok
    ok, _ = validate_tool_result("no_such_tool", {}, {"anything": 1})
    assert ok
