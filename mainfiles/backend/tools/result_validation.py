"""Semantic validation of tool results (SG-0493).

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
"""
from __future__ import annotations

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
    try:
        return Path(returned.strip()).resolve() == requested_path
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


VALIDATORS: dict[str, Any] = {
    "calculate_arithmetic": _validate_calculator,
    "web_search": _validate_web_search,
    "read_file": _validate_read_file,
    "list_files": _validate_list_files,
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
