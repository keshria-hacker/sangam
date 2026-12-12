"""Per-tool result schemas for the built-in tools (SG-0393, D-VC-9/D-VC-10).

``TOOL_RESULT_SCHEMAS`` is the expected shape of each builtin tool's
successful result ``data`` dict, as a JSON Schema (D-VC-1 subset,
validated by ``backend/output_validation.py``). The schemas describe
the handlers' actual return dicts (read from ``builtin.py``,
``charts.py``, ``calculator.py`` and ``code_graph.py``), not an
idealised shape. Error dicts (``{"error": ...}``) are never
shape-validated — they are already errors (the ``result_validation.py``
precedent).

Handling (D-VC-10, in ``executor.py``): a result that fails its shape
check is FLAGGED, not errored — a ``[Warning: ...]`` line naming the
first mismatches is prepended to the content, ``is_error`` stays
False, ``data`` stays the raw result, and semantic validation is
skipped for that result (its shape is already broken; the semantic
validators assume the shape). A shape-valid result proceeds to
semantic validation unchanged. A validator exception fails open (log
+ proceed as valid) so a validator bug can never crash a turn.

Scope (D-VC-11): the 17 builtin tools (13 + P7-8 calendar x4) registered by
``register_builtin_tools``. MCP-bridged tools and extension-registered
tools are out of scope — their result shapes are provider- /
third-party-defined, not Sangam-defined — and ``validate_tool_result_shape``
returns valid (no opinion) for a tool with no schema.
"""
from __future__ import annotations

from typing import Any

from ..output_validation import validate_output

_TOOL_RESULT = {
    "type": "object",
    "additionalProperties": True,
}


def _schema(properties: dict[str, Any], required: list[str]) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": properties,
        "required": required,
        "additionalProperties": True,
    }


TOOL_RESULT_SCHEMAS: dict[str, dict[str, Any]] = {
    # web_search_handler returns {"results": [{title, snippet, url}], "query": ...}.
    "web_search": _schema({
        "results": {
            "type": "array",
            "items": _schema({
                "title": {"type": "string"},
                "snippet": {"type": "string"},
                "url": {"type": "string"},
            }, ["title", "snippet", "url"]),
        },
        "query": {"type": "string"},
    }, ["results", "query"]),
    # calculate_arithmetic returns {"expression": ..., "exact_result": ...}.
    "calculate_arithmetic": _schema({
        "expression": {"type": "string"},
        "exact_result": {"type": "string"},
    }, ["expression", "exact_result"]),
    # read_file_handler returns {"content", "path", "size"}.
    "read_file": _schema({
        "content": {"type": "string"},
        "path": {"type": "string"},
        "size": {"type": "integer"},
    }, ["content", "path", "size"]),
    # list_files_handler returns {"files": [{name, type, size}], "path"}.
    # Directories carry size null.
    "list_files": _schema({
        "files": {
            "type": "array",
            "items": _schema({
                "name": {"type": "string"},
                "type": {"type": "string", "enum": ["file", "directory"]},
                "size": {"type": ["integer", "null"]},
            }, ["name", "type", "size"]),
        },
        "path": {"type": "string"},
    }, ["files", "path"]),
    # write_file_handler returns {"ok": True, "path", "size", "diff"}.
    "write_file": _schema({
        "ok": {"const": True},
        "path": {"type": "string"},
        "size": {"type": "integer"},
        "diff": {"type": "string"},
    }, ["ok", "path", "size"]),
    # edit_file_handler returns {"ok": True, "path", "replacements": 1,
    # "other_matches", "diff"}.
    "edit_file": _schema({
        "ok": {"const": True},
        "path": {"type": "string"},
        "replacements": {"const": 1},
        "other_matches": {"type": "integer"},
        "diff": {"type": "string"},
    }, ["ok", "path", "replacements"]),
    # execute_code_handler returns {"stdout", "stderr", "returncode"}.
    # A non-zero returncode is legitimate (the code ran and failed).
    "execute_code": _schema({
        "stdout": {"type": "string"},
        "stderr": {"type": "string"},
        "returncode": {"type": "integer"},
    }, ["stdout", "stderr", "returncode"]),
    # run_bash_handler returns {"ok", "returncode", "stdout", "stderr", "command"}.
    "run_bash": _schema({
        "ok": {"type": "boolean"},
        "returncode": {"type": "integer"},
        "stdout": {"type": "string"},
        "stderr": {"type": "string"},
        "command": {"type": "string"},
    }, ["ok", "returncode", "stdout", "stderr", "command"]),
    # generate_image_handler returns {"image_url", "media_id",
    # "mime_type", "markdown"}.
    "generate_image": _schema({
        "image_url": {"type": "string"},
        "media_id": {"type": "string"},
        "mime_type": {"type": "string", "pattern": "^image/"},
        "markdown": {"type": "string"},
    }, ["image_url", "media_id", "mime_type", "markdown"]),
    # code_map_handler returns one of two shapes: explain
    # {"symbol", "called_by", "calls", "call_count", "call_out_count",
    # ...symbol info} or path {"path", "hops"} / {"path": [], "message"}.
    "code_map": {
        "anyOf": [
            _schema({
                "symbol": {"type": "string"},
                "called_by": {"type": "array", "items": {"type": "string"}},
                "calls": {"type": "array", "items": {"type": "string"}},
                "call_count": {"type": "integer"},
                "call_out_count": {"type": "integer"},
            }, ["symbol", "called_by", "calls", "call_count", "call_out_count"]),
            _schema({
                "path": {"type": "array", "items": {"type": "string"}},
                "hops": {"type": "integer"},
            }, ["path", "hops"]),
            _schema({
                "path": {"type": "array", "maxItems": 0},
                "message": {"type": "string"},
            }, ["path", "message"]),
        ],
    },
    # render_motion_scene_handler returns {"job_id", "status": "rendering",
    # "engine", "note"} on success (P3-41; the video renders async, so the
    # tool never returns a video path). Error dicts are never shape-validated.
    "render_motion_scene": _schema({
        "job_id": {"type": "string"},
        "status": {"const": "rendering"},
        "engine": {"type": "string"},
        "note": {"type": "string"},
    }, ["job_id", "status", "engine", "note"]),
    # create_bar_chart returns {"title", "rows": [{label, value}]}.
    "create_bar_chart": _schema({
        "title": {"type": "string"},
        "rows": {
            "type": "array",
            "minItems": 1,
            "items": _schema({
                "label": {"type": "string"},
                "value": {"type": "number"},
            }, ["label", "value"]),
        },
    }, ["title", "rows"]),
    # create_line_chart returns the bar shape plus {"kind": "line"}.
    "create_line_chart": _schema({
        "title": {"type": "string"},
        "rows": {
            "type": "array",
            "minItems": 2,
            "items": _schema({
                "label": {"type": "string"},
                "value": {"type": "number"},
            }, ["label", "value"]),
        },
        "kind": {"const": "line"},
    }, ["title", "rows", "kind"]),
    # P7-8 calendar tools.
    "calendar_list_events": _schema({
        "events": {"type": "array", "items": _schema({
            "event_id": {"type": "string"}, "title": {"type": "string"},
            "occurrence_start": {"type": "string"},
            "occurrence_end": {"type": "string"},
        }, ["event_id", "title", "occurrence_start", "occurrence_end"])},
        "count": {"type": "integer"},
    }, ["events", "count"]),
    "calendar_create_event": _schema({
        "ok": {"const": True}, "event": _TOOL_RESULT,
    }, ["ok", "event"]),
    "calendar_update_event": _schema({
        "ok": {"const": True}, "event": _TOOL_RESULT,
    }, ["ok", "event"]),
    "calendar_delete_event": _schema({
        "ok": {"const": True}, "deleted": {"type": "string"},
    }, ["ok", "deleted"]),
    # P7-9 email tools (list/read/draft; no send tool exists).
    "email_list_messages": _schema({
        "messages": {"type": "array", "items": _schema({
            "message_id": {"type": "string"},
            "subject": {"type": "string"},
            "sender": {"type": "string"},
        }, ["message_id", "subject", "sender"])},
        "count": {"type": "integer"},
    }, ["messages", "count"]),
    "email_read_message": _schema({
        "ok": {"const": True}, "message": _TOOL_RESULT,
    }, ["ok", "message"]),
    "email_create_draft": _schema({
        "ok": {"const": True}, "draft": _TOOL_RESULT,
        "note": {"type": "string"},
    }, ["ok", "draft", "note"]),
    # P7-10 programmatic tools (ok/result|error/output/tool_calls).
    "run_programmatic_tools": _schema({
        "ok": {"type": "boolean"},
        "output": {"type": "string"},
        "tool_calls": {"type": "array"},
        "duration_ms": {"type": "integer"},
    }, ["ok", "output", "tool_calls", "duration_ms"]),
}


def validate_tool_result_shape(
    tool_name: str, result: Any
) -> tuple[bool, list[str]]:
    """Validate a tool result against its per-tool schema (D-VC-9).

    Returns ``(ok, mismatches)`` where each mismatch is
    ``"<path>: <message>"``. A tool with no schema (MCP-bridged or
    extension-registered tools, D-VC-11) returns ``(True, [])`` — no
    schema, no opinion. A non-dict result fails with one mismatch.
    """
    schema = TOOL_RESULT_SCHEMAS.get(tool_name)
    if schema is None:
        return True, []
    if not isinstance(result, dict):
        return False, [f"result must be an object, got {type(result).__name__}"]
    outcome = validate_output(result, schema)
    if outcome["valid"]:
        return True, []
    return False, [
        f"{error['path'] or '/'}: {error['message']}"
        for error in outcome["errors"]
    ]


__all__ = ["TOOL_RESULT_SCHEMAS", "validate_tool_result_shape"]
