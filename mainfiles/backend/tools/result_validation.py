"""Semantic validation of tool results (SG-0493, SG-0282).

Envelope typing (``response_events.py`` / ``tools/schemas.py``) checks
the *shape* of a tool result, not whether it is semantically valid:
a calculator result that does not match its expression, or a search
result that has nothing to do with the query, would otherwise reach
the user as a good result. These validators are pure functions over
``(tool_name, arguments, result)`` and return ``(ok, reason)``; the
executor calls them after a successful handler result and turns an
invalid result into an error ToolResult instead of surfacing it.

Only tools with a validator listed in ``VALIDATORS`` are checked;
every other tool passes through unchanged. A handler error dict
(``{"error": ...}``) is never validated — it is already an error.

Validated tools (SG-0282: all 12 builtin tools) —
``calculate_arithmetic`` (recomputed), ``web_search`` (completeness +
query relevance), ``read_file`` / ``list_files`` (path match),
``write_file`` (path + size), ``edit_file`` (path + one replacement),
``execute_code`` / ``run_bash`` (typed stdout/stderr/returncode,
command match for bash), ``generate_image`` (URL/id/mime/markdown),
``code_map`` (explain/path shapes), ``create_bar_chart`` /
``create_line_chart`` (title + typed rows, kind for line). A non-zero
returncode is a legitimate result, never invalid: the code ran and
failed, and the failure is the answer.
"""
from __future__ import annotations

import math
import re
from typing import Any

# Query keywords shorter than this are too generic to prove relevance
# ("the", "how", "what" match almost any snippet).
_MIN_KEYWORD_LEN = 4


def _validate_calculator(arguments: dict, result: dict) -> tuple[bool, str | None]:
    """Recompute the expression; the result must match exactly."""
    from .calculator import calculate_arithmetic

    expression = arguments.get("expression")
    if not isinstance(expression, str) or not expression.strip():
        return False, "calculator call has no expression to verify"
    if result.get("expression") != expression.strip():
        return False, "calculator result is for a different expression"
    try:
        expected = calculate_arithmetic(expression)["exact_result"]
    except ValueError as exc:
        return False, f"calculator expression is not verifiable: {exc}"
    if result.get("exact_result") != expected:
        return (
            False,
            f"calculator result {result.get('exact_result')!r} does not match "
            f"the recomputed result {expected!r} for {expression.strip()!r}",
        )
    return True, None


def _validate_web_search(arguments: dict, result: dict) -> tuple[bool, str | None]:
    """Every result needs url + title + snippet; at least one result
    must share a content keyword with the query."""
    results = result.get("results")
    if not isinstance(results, list) or not results:
        return False, "web search returned no results"
    for item in results:
        if not isinstance(item, dict):
            return False, "web search result is not an object"
        for field in ("url", "title", "snippet"):
            value = item.get(field)
            if not isinstance(value, str) or not value.strip():
                return False, f"web search result is missing a non-empty {field!r}"
    query = arguments.get("query") or ""
    keywords = {
        word.lower()
        for word in re.findall(r"[a-z0-9]+", str(query).lower())
        if len(word) >= _MIN_KEYWORD_LEN
    }
    if keywords:
        haystacks = [
            f"{item.get('title', '')} {item.get('snippet', '')}".lower()
            for item in results
        ]
        if not any(
            keyword in haystack for keyword in keywords for haystack in haystacks
        ):
            return False, "no web search result mentions the query"
    return True, None


def _path_matches(requested: Any, returned: Any) -> bool:
    """True when the returned path is the requested path.

    Handlers return the resolved absolute path while callers may pass
    a workspace-relative one (including ``"."``), so relative requests
    are resolved against the workspace root before comparing.
    """
    if not isinstance(requested, str) or not requested.strip():
        return False
    if not isinstance(returned, str) or not returned.strip():
        return False
    from pathlib import Path

    from ..config import settings

    requested_path = Path(requested.strip())
    if not requested_path.is_absolute():
        requested_path = (settings.WORKSPACE_ROOT / requested_path).resolve()
    returned_path = Path(returned.strip())
    if not returned_path.is_absolute():
        # A handler may echo the request verbatim (workspace-relative);
        # resolve it in the same workspace terms as the request.
        returned_path = (settings.WORKSPACE_ROOT / returned_path).resolve()
    try:
        return returned_path.resolve() == requested_path.resolve()
    except (OSError, RuntimeError):
        return False


def _validate_read_file(arguments: dict, result: dict) -> tuple[bool, str | None]:
    """The result must be the requested file's content."""
    if not _path_matches(arguments.get("path"), result.get("path")):
        return False, "read_file result is for a different path"
    if not isinstance(result.get("content"), str):
        return False, "read_file result has no text content"
    return True, None


def _validate_list_files(arguments: dict, result: dict) -> tuple[bool, str | None]:
    """The listing must be for the requested directory, with typed entries."""
    if not _path_matches(arguments.get("path", "."), result.get("path")):
        return False, "list_files result is for a different directory"
    files = result.get("files")
    if not isinstance(files, list):
        return False, "list_files result has no file list"
    for entry in files:
        if not isinstance(entry, dict):
            return False, "list_files entry is not an object"
        if not isinstance(entry.get("name"), str) or not entry["name"]:
            return False, "list_files entry is missing a name"
        if entry.get("type") not in ("file", "directory"):
            return False, "list_files entry has an unknown type"
    return True, None


def _validate_write_file(arguments: dict, result: dict) -> tuple[bool, str | None]:
    """The write must have succeeded at the requested path, with the
    size the caller wrote."""
    if result.get("ok") is not True:
        return False, "write_file result does not report success"
    if not _path_matches(arguments.get("path"), result.get("path")):
        return False, "write_file result is for a different path"
    content = arguments.get("content")
    if not isinstance(content, str):
        return False, "write_file call has no text content to verify"
    if result.get("size") != len(content):
        return False, "write_file result size does not match the written content"
    return True, None


def _validate_edit_file(arguments: dict, result: dict) -> tuple[bool, str | None]:
    """The edit must have replaced exactly one occurrence at the
    requested path."""
    if result.get("ok") is not True:
        return False, "edit_file result does not report success"
    if not _path_matches(arguments.get("path"), result.get("path")):
        return False, "edit_file result is for a different path"
    if result.get("replacements") != 1:
        return False, "edit_file result did not replace exactly one occurrence"
    return True, None


def _validate_execute_code(arguments: dict, result: dict) -> tuple[bool, str | None]:
    """stdout/stderr must be strings and returncode an int. A non-zero
    returncode is legitimate (the code ran and failed) — only the
    types are validated, never the outcome."""
    if not isinstance(result.get("stdout"), str):
        return False, "execute_code result has no stdout text"
    if not isinstance(result.get("stderr"), str):
        return False, "execute_code result has no stderr text"
    if type(result.get("returncode")) is not int:
        return False, "execute_code result has no integer returncode"
    return True, None


def _validate_run_bash(arguments: dict, result: dict) -> tuple[bool, str | None]:
    """Typed stdout/stderr/returncode, and the result must be for the
    command that was requested."""
    if not isinstance(result.get("ok"), bool):
        return False, "run_bash result has no boolean ok flag"
    if type(result.get("returncode")) is not int:
        return False, "run_bash result has no integer returncode"
    if not isinstance(result.get("stdout"), str):
        return False, "run_bash result has no stdout text"
    if not isinstance(result.get("stderr"), str):
        return False, "run_bash result has no stderr text"
    if result.get("command") != arguments.get("command"):
        return False, "run_bash result is for a different command"
    return True, None


def _validate_generate_image(arguments: dict, result: dict) -> tuple[bool, str | None]:
    """The image URL, media id and mime type must be present, and the
    markdown must embed the returned URL."""
    url = result.get("image_url")
    if not isinstance(url, str) or not url.strip():
        return False, "generate_image result has no image URL"
    if not isinstance(result.get("media_id"), str) or not result["media_id"].strip():
        return False, "generate_image result has no media id"
    mime_type = result.get("mime_type")
    if not isinstance(mime_type, str) or not mime_type.startswith("image/"):
        return False, "generate_image result has no image mime type"
    markdown = result.get("markdown")
    if not isinstance(markdown, str) or url not in markdown:
        return False, "generate_image markdown does not embed the image URL"
    return True, None


def _validate_code_map(arguments: dict, result: dict) -> tuple[bool, str | None]:
    """explain: the symbol plus consistent caller/callee lists.
    path: a list of symbols with hops == len(path) - 1, or an empty
    path carrying the no-path message."""
    query = arguments.get("query")
    if query == "explain":
        if not isinstance(result.get("symbol"), str) or not result["symbol"]:
            return False, "code_map explain result has no symbol"
        for key in ("called_by", "calls"):
            if not isinstance(result.get(key), list):
                return False, f"code_map explain result has no {key} list"
        if result.get("call_count") != len(result["called_by"]):
            return False, "code_map explain call_count does not match called_by"
        if result.get("call_out_count") != len(result["calls"]):
            return False, "code_map explain call_out_count does not match calls"
        return True, None
    if query == "path":
        path = result.get("path")
        if not isinstance(path, list) or not all(isinstance(s, str) for s in path):
            return False, "code_map path result has no symbol path"
        if path:
            if result.get("hops") != len(path) - 1:
                return False, "code_map path hops do not match the path length"
        elif not isinstance(result.get("message"), str) or not result["message"]:
            return False, "code_map empty path carries no message"
        return True, None
    return False, "code_map call has no recognised query to verify"


def _validate_chart_rows(arguments: dict, result: dict) -> tuple[bool, str | None]:
    """Shared chart-row check: the result must be for the requested
    title, with rows of {label, value} — non-empty labels and finite
    numbers."""
    if arguments.get("title") is not None and result.get("title") != arguments.get("title"):
        return False, "chart result is for a different title"
    title = result.get("title")
    if not isinstance(title, str) or not title.strip():
        return False, "chart result has no title"
    rows = result.get("rows")
    if not isinstance(rows, list) or not rows:
        return False, "chart result has no rows"
    for row in rows:
        if not isinstance(row, dict):
            return False, "chart row is not an object"
        label = row.get("label")
        if not isinstance(label, str) or not 1 <= len(label.strip()) <= 80:
            return False, "chart row has no usable label"
        value = row.get("value")
        if type(value) not in (int, float) or not math.isfinite(value):
            return False, "chart row has no finite numeric value"
    return True, None


def _validate_bar_chart(arguments: dict, result: dict) -> tuple[bool, str | None]:
    return _validate_chart_rows(arguments, result)


def _validate_line_chart(arguments: dict, result: dict) -> tuple[bool, str | None]:
    ok, reason = _validate_chart_rows(arguments, result)
    if not ok:
        return ok, reason
    if result.get("kind") != "line":
        return False, "line chart result is not marked as a line chart"
    return True, None


VALIDATORS: dict[str, Any] = {
    "calculate_arithmetic": _validate_calculator,
    "web_search": _validate_web_search,
    "read_file": _validate_read_file,
    "list_files": _validate_list_files,
    "write_file": _validate_write_file,
    "edit_file": _validate_edit_file,
    "execute_code": _validate_execute_code,
    "run_bash": _validate_run_bash,
    "generate_image": _validate_generate_image,
    "code_map": _validate_code_map,
    "create_bar_chart": _validate_bar_chart,
    "create_line_chart": _validate_line_chart,
}


def validate_tool_result(
    tool_name: str, arguments: dict[str, Any], result: Any
) -> tuple[bool, str | None]:
    """Validate one successful tool result. Returns (ok, reason).

    Tools without a validator, and results that are not dicts, pass
    through: a validator can only judge a result shape it knows.
    """
    validator = VALIDATORS.get(tool_name)
    if validator is None:
        return True, None
    if not isinstance(result, dict):
        return False, f"{tool_name} result is not an object"
    if "error" in result:
        return True, None  # handler errors are already errors
    return validator(arguments, result)


__all__ = ["VALIDATORS", "validate_tool_result"]
