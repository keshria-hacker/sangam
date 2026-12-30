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

Scope (D-VC-11): the 77 builtin tools (P47: +7 workflow, +5 surface/settings) (21 + P8-CODE-1 git x4 +
P8-AGENT-2 ask_user/wait_timer/diary_write + P9-AGENT-LIVE feature x20
+ P10-AGENT feature x14 + P16-LEFTOVERS edit_photo
+ P17-EXTRACT extract_web_page) registered by
+ P17-CAPABILITY everyday_tool) registered by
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
    # P8-CODE-1 typed git tools (code_workspace return dicts).
    "git_status": _schema({
        "branch": {"type": "string"}, "upstream": {"type": "string"},
        "ahead": {"type": "integer"}, "behind": {"type": "integer"},
        "clean": {"type": "boolean"},
        "files": {"type": "array", "items": _schema({
            "path": {"type": "string"}, "state": {"type": "string"},
            "index": {"type": "string"}, "worktree": {"type": "string"},
        }, ["path", "state", "index", "worktree"])},
        "scope": {"type": "string"},
    }, ["branch", "upstream", "ahead", "behind", "clean", "files", "scope"]),
    "git_diff": _schema({
        "diff": {"type": "string"}, "truncated": {"type": "boolean"},
        "staged": {"type": "boolean"}, "path": {"type": "string"},
        "empty": {"type": "boolean"},
    }, ["diff", "truncated", "staged", "path", "empty"]),
    "git_log": _schema({
        "commits": {"type": "array", "items": _schema({
            "sha": {"type": "string"}, "short": {"type": "string"},
            "author": {"type": "string"}, "date": {"type": "string"},
            "subject": {"type": "string"},
        }, ["sha", "short", "author", "date", "subject"])},
        "scope": {"type": "string"},
    }, ["commits", "scope"]),
    "git_commit": _schema({
        "committed": {"const": True}, "sha": {"type": "string"},
        "paths": {"type": "array", "items": {"type": "string"}},
        "output": {"type": "string"},
    }, ["committed", "sha", "paths", "output"]),
    # P8-AGENT-2 agent-in-chat tools (loop-intercepted result dicts;
    # the registry handlers return {"error": ...} outside a live run,
    # and error dicts are never shape-validated).
    "ask_user": _schema({
        "answer": {"type": "string"},
    }, ["answer"]),
    "wait_timer": _schema({
        "ok": {"const": True}, "waited_seconds": {"type": "integer"},
        "reason": {"type": "string"},
    }, ["ok", "waited_seconds", "reason"]),
    "diary_write": _schema({
        "ok": {"const": True}, "diary_entry_id": {"type": "string"},
    }, ["ok", "diary_entry_id"]),
    # P7-10 programmatic tools (ok/result|error/output/tool_calls).
    "run_programmatic_tools": _schema({
        "ok": {"type": "boolean"},
        "output": {"type": "string"},
        "tool_calls": {"type": "array"},
        "duration_ms": {"type": "integer"},
    }, ["ok", "output", "tool_calls", "duration_ms"]),

    # P9-AGENT-LIVE feature tools (feature_tools.py return dicts).
    "memory_recall": _schema({
        "memories": {"type": "array", "items": _schema({
            "id": {"type": "string"}, "content": {"type": "string"},
            "kind": {"type": "string"}}, ["id", "content", "kind"])},
        "count": {"type": "integer"},
    }, ["memories", "count"]),
    "memory_save": _schema({
        "ok": {"const": True}, "memory_id": {"type": "string"},
        "content": {"type": "string"},
    }, ["ok", "memory_id", "content"]),
    "knowledge_search": _schema({
        "query": {"type": "string"},
        "results": {"type": "array", "items": _schema({
            "type": {"type": "string"}, "id": {"type": "string"},
            "label": {"type": "string"}}, ["type", "id", "label"])},
        "count": {"type": "integer"},
    }, ["query", "results", "count"]),
    "search_chats": _schema({
        "chats": {"type": "array", "items": _schema({
            "id": {"type": "string"}, "title": {"type": "string"}},
            ["id", "title"])},
        "count": {"type": "integer"},
    }, ["chats", "count"]),
    "list_notes": _schema({
        "notes": {"type": "array", "items": _schema({
            "id": {"type": "string"}, "title": {"type": "string"}},
            ["id", "title"])},
        "count": {"type": "integer"},
    }, ["notes", "count"]),
    "create_note": _schema({
        "ok": {"const": True}, "note": _TOOL_RESULT,
    }, ["ok", "note"]),
    "list_artifacts": _schema({
        "artifacts": {"type": "array", "items": _schema({
            "id": {"type": "string"}, "title": {"type": "string"},
            "type": {"type": "string"}}, ["id", "title", "type"])},
        "count": {"type": "integer"},
    }, ["artifacts", "count"]),
    "create_artifact": _schema({
        "ok": {"const": True}, "artifact": _TOOL_RESULT,
        "warnings": {"type": "array", "items": {"type": "string"}},
    }, ["ok", "artifact", "warnings"]),
    "list_automations": _schema({
        "automations": {"type": "array", "items": _schema({
            "id": {"type": "string"}, "name": {"type": "string"},
            "enabled": {"type": "boolean"}}, ["id", "name", "enabled"])},
        "workflows": {"type": "array"},
        "count": {"type": "integer"},
    }, ["automations", "workflows", "count"]),
    "create_automation": _schema({
        "ok": {"const": True}, "automation": _TOOL_RESULT,
        "note": {"type": "string"},
    }, ["ok", "automation", "note"]),
    "list_life_entries": _schema({
        "entries": {"type": "array", "items": _schema({
            "id": {"type": "string"}, "kind": {"type": "string"},
            "title": {"type": "string"}}, ["id", "kind", "title"])},
        "count": {"type": "integer"},
    }, ["entries", "count"]),
    "add_life_entry": _schema({
        "ok": {"const": True}, "entry": _TOOL_RESULT,
    }, ["ok", "entry"]),
    "budget_status": _schema({
        "ok": {"const": True}, "spend": _TOOL_RESULT,
        "policy": _TOOL_RESULT,
    }, ["ok", "spend", "policy"]),
    "what_needs_me": _schema({
        "ok": {"const": True}, "summary": {"type": "string"},
        "counts": _TOOL_RESULT, "held_count": {"type": "integer"},
        "quiet_now": {"type": "boolean"},
        "items": {"type": "array", "items": _TOOL_RESULT},
    }, ["ok", "summary", "counts", "held_count", "quiet_now", "items"]),
    "queue_for_night": _schema({
        "ok": {"const": True}, "created": {"type": "boolean"},
        "item": _TOOL_RESULT, "note": {"type": "string"},
    }, ["ok", "created", "item", "note"]),
    "night_report": _schema({
        "ok": {"const": True}, "report": _TOOL_RESULT,
        "summary": {"type": "string"}, "counts": _TOOL_RESULT,
    }, ["ok", "report", "summary", "counts"]),
    # P50-JARVIS night queue management + telling preferences.
    "list_night_queue": _schema({
        "ok": {"const": True},
        "items": {"type": "array", "items": _TOOL_RESULT},
        "count": {"type": "integer"},
        "queued_count": {"type": "integer"},
        "summary": {"type": "string"},
    }, ["ok", "items", "count", "queued_count", "summary"]),
    "cancel_night_item": _schema({
        "ok": {"const": True}, "item": _TOOL_RESULT,
        "summary": {"type": "string"},
    }, ["ok", "item", "summary"]),
    "get_telling_preferences": _schema({
        "ok": {"const": True}, "preferences": _TOOL_RESULT,
        "summary": {"type": "string"},
    }, ["ok", "preferences", "summary"]),
    "set_telling_preferences": _schema({
        "ok": {"const": True}, "preferences": _TOOL_RESULT,
        "summary": {"type": "string"},
    }, ["ok", "preferences", "summary"]),
    "list_models_status": _schema({
        "models": {"type": "array", "items": _schema({
            "id": {"type": "string"}, "name": {"type": "string"},
            "provider": {"type": "string"},
            "can_drive_tools": {"type": "boolean"},
            "note": {"type": "string"}},
            ["id", "name", "provider", "can_drive_tools", "note"])},
        "count": {"type": "integer"},
    }, ["models", "count"]),
    "list_connectors_status": _schema({
        "connectors": {"type": "array", "items": _schema({
            "name": {"type": "string"}, "label": {"type": "string"},
            "connected": {"type": "boolean"}},
            ["name", "label", "connected"])},
        "count": {"type": "integer"},
    }, ["connectors", "count"]),
    "list_agents_skills": _schema({
        "agents": {"type": "array", "items": _schema({
            "id": {"type": "string"}, "name": {"type": "string"}},
            ["id", "name"])},
        "skills": {"type": "array"},
        "count": {"type": "integer"},
    }, ["agents", "skills", "count"]),
    "speak_text": _schema({
        "ok": {"const": True}, "audio": _TOOL_RESULT,
        "note": {"type": "string"},
    }, ["ok", "audio", "note"]),
    # edit_photo_handler returns {ok, image, media_id, image_url,
    # mime_type, method, markdown, note} (P16-LEFTOVERS).
    "edit_photo": _schema({
        "ok": {"const": True}, "image": _TOOL_RESULT,
        "media_id": {"type": "string"},
        "image_url": {"type": "string"},
        "mime_type": {"type": "string"},
        "method": {"type": "string"},
        "markdown": {"type": "string"},
        "note": {"type": "string"},
    }, ["ok", "image", "media_id", "image_url", "mime_type",
        "method", "markdown", "note"]),
    # extract_web_page_handler returns {ok, kind, url, title,
    # markdown, headings, links, images, tables, lists, code_blocks,
    # feeds, entries, structured_data, metadata, warnings,
    # word_count, reading_time_minutes, truncated}
    # (P17-EXTRACT, deepened P18-EXTRACT).
    "extract_web_page": _schema({
        "ok": {"const": True}, "kind": {"type": "string"},
        "url": {"type": "string"},
        "title": {"type": "string"}, "markdown": {"type": "string"},
        "headings": {"type": "array"}, "links": {"type": "array"},
        "images": {"type": "array"}, "tables": {"type": "array"},
        "lists": {"type": "array"}, "code_blocks": {"type": "array"},
        "feeds": {"type": "array"}, "entries": {"type": "array"},
        "structured_data": {"type": "array"},
        "metadata": {"type": "object"}, "warnings": {"type": "array"},
        "word_count": {"type": "integer"},
        "reading_time_minutes": {"type": "integer"},
        "truncated": {"type": "boolean"},
        # RAB-F (given #125) batch mode adds these; single-page
        # results omit them.
        "pages": {"type": "array"}, "count": {"type": "integer"},
        "succeeded": {"type": "integer"}, "failed": {"type": "integer"},
    }, ["ok", "kind", "url", "title", "markdown", "headings", "links",
        "images", "tables", "lists", "code_blocks", "feeds",
        "entries", "structured_data", "metadata", "warnings",
        "word_count", "reading_time_minutes", "truncated"]),
    # everyday_tool_handler returns the split/format dicts (P17).
    "everyday_tool": _schema({
        "ok": {"type": "boolean"},
        "balances": {"type": "array"},
        "transfers": {"type": "array"},
        "output": {"type": "string"},
        "error": {"type": "string"},
        "note": {"type": "string"},
    }, ["ok"]),
    "publish_artifact": _schema({
        "ok": {"const": True}, "page": _TOOL_RESULT,
        "url": {"type": "string"}, "note": {"type": "string"},
    }, ["ok", "page", "url", "note"]),
    "list_eval_tasks": _schema({
        "eval_tasks": {"type": "array", "items": _schema({
            "id": {"type": "string"}, "name": {"type": "string"},
            "approved": {"type": "boolean"}},
            ["id", "name", "approved"])},
        "count": {"type": "integer"},
    }, ["eval_tasks", "count"]),
    "create_eval_task": _schema({
        "ok": {"const": True}, "eval_task": _TOOL_RESULT,
        "note": {"type": "string"},
    }, ["ok", "eval_task", "note"]),
    # P10-AGENT feature tools (feature_tools.py return dicts).
    "get_artifact": _schema({
        "ok": {"const": True}, "artifact": _TOOL_RESULT,
        "content": {"type": "string"},
        "truncated": {"type": "boolean"},
    }, ["ok", "artifact", "content", "truncated"]),
    "update_artifact": _schema({
        "ok": {"const": True}, "artifact": _TOOL_RESULT,
        "previous_version": {"type": "integer"},
        "note": {"type": "string"},
    }, ["ok", "artifact", "previous_version", "note"]),
    "delete_artifact": _schema({
        "ok": {"const": True}, "deleted": _TOOL_RESULT,
        "note": {"type": "string"},
    }, ["ok", "deleted", "note"]),
    "update_note": _schema({
        "ok": {"const": True}, "note": _TOOL_RESULT,
        "previous": _TOOL_RESULT,
    }, ["ok", "note", "previous"]),
    "delete_note": _schema({
        "ok": {"const": True}, "deleted": _TOOL_RESULT,
        "note": {"type": "string"},
    }, ["ok", "deleted", "note"]),
    "set_automation_enabled": _schema({
        "ok": {"const": True}, "automation": _TOOL_RESULT,
        "note": {"type": "string"},
    }, ["ok", "automation", "note"]),
    "delete_automation": _schema({
        "ok": {"const": True}, "deleted": _TOOL_RESULT,
        "note": {"type": "string"},
    }, ["ok", "deleted", "note"]),
    # P51-JARVIS automation depth + extensions status.
    "update_automation": _schema({
        "ok": {"const": True}, "automation": _TOOL_RESULT,
        "summary": {"type": "string"}, "note": {"type": "string"},
    }, ["ok", "automation", "summary", "note"]),
    "run_automation_now": _schema({
        "ok": {"const": True}, "automation": _TOOL_RESULT,
        "run": _TOOL_RESULT, "summary": {"type": "string"},
        "note": {"type": "string"},
    }, ["ok", "automation", "run", "summary", "note"]),
    "list_automation_runs": _schema({
        "ok": {"const": True}, "automation": _TOOL_RESULT,
        "runs": {"type": "array", "items": _TOOL_RESULT},
        "count": {"type": "integer"},
        "summary": {"type": "string"},
    }, ["ok", "automation", "runs", "count", "summary"]),
    "list_extensions": _schema({
        "ok": {"const": True},
        "extensions": {"type": "array", "items": _TOOL_RESULT},
        "count": {"type": "integer"},
        "total_matched": {"type": "integer"},
        "summary": {"type": "string"},
    }, ["ok", "extensions", "count", "total_matched", "summary"]),
    "delete_life_entry": _schema({
        "ok": {"const": True}, "deleted": _TOOL_RESULT,
        "note": {"type": "string"},
    }, ["ok", "deleted", "note"]),
    "list_projects": _schema({
        "projects": {"type": "array", "items": _schema({
            "id": {"type": "string"}, "name": {"type": "string"}},
            ["id", "name"])},
        "count": {"type": "integer"},
    }, ["projects", "count"]),
    "create_project": _schema({
        "ok": {"const": True}, "project": _TOOL_RESULT,
    }, ["ok", "project"]),
    "list_goals_tasks": _schema({
        "goals": {"type": "array"}, "tasks": {"type": "array"},
        "count": {"type": "integer"},
    }, ["goals", "tasks", "count"]),
    "create_goal": _schema({
        "ok": {"const": True}, "goal": _TOOL_RESULT,
    }, ["ok", "goal"]),
    "create_task": _schema({
        "ok": {"const": True}, "task": _TOOL_RESULT,
    }, ["ok", "task"]),
    "update_task_status": _schema({
        "ok": {"const": True}, "task": _TOOL_RESULT,
        "previous_status": {"type": "string"},
    }, ["ok", "task", "previous_status"]),
    # P47-WORKFLOW-AGENT workflow graph tools.
    "get_workflow": _schema({
        "ok": {"const": True}, "workflow": _TOOL_RESULT,
        "definition": {"type": "object"},
    }, ["ok", "workflow", "definition"]),
    "create_workflow": _schema({
        "ok": {"const": True}, "workflow": _TOOL_RESULT,
        "note": {"type": "string"},
    }, ["ok", "workflow", "note"]),
    "update_workflow": _schema({
        "ok": {"const": True}, "workflow": _TOOL_RESULT,
        "previous_version": {"type": "integer"},
        "diff": {"type": "object"}, "note": {"type": "string"},
    }, ["ok", "workflow", "previous_version", "diff", "note"]),
    "set_workflow_enabled": _schema({
        "ok": {"const": True}, "workflow": _TOOL_RESULT,
        "previous_enabled": {"type": "boolean"},
        "note": {"type": "string"},
    }, ["ok", "workflow", "previous_enabled", "note"]),
    "delete_workflow": _schema({
        "ok": {"const": True}, "deleted": _TOOL_RESULT,
        "note": {"type": "string"},
    }, ["ok", "deleted", "note"]),
    "run_workflow": _schema({
        "ok": {"const": True}, "run": _TOOL_RESULT,
        "workflow": _TOOL_RESULT, "note": {"type": "string"},
    }, ["ok", "run", "workflow", "note"]),
    "test_workflow_node": _schema({
        "ok": {"const": True}, "result": _TOOL_RESULT,
        "note": {"type": "string"},
    }, ["ok", "result", "note"]),
    # P48-DELEGATE (feature_tools delegation return dicts).
    "list_agents": _schema({
        "ok": {"const": True},
        "agents": {"type": "array", "items": _schema({
            "id": {"type": "string"}, "name": {"type": "string"}},
            ["id", "name"])},
        "count": {"type": "integer"}, "note": {"type": "string"},
    }, ["ok", "agents", "count", "note"]),
    "delegate_to_agent": _schema({
        "ok": {"const": True}, "delegation": _TOOL_RESULT,
        "agent": _TOOL_RESULT, "note": {"type": "string"},
    }, ["ok", "delegation", "agent", "note"]),
    "get_delegation": _schema({
        "ok": {"const": True}, "note": {"type": "string"},
    }, ["ok", "note"]),
    "cancel_delegation": _schema({
        "ok": {"const": True}, "delegation": _TOOL_RESULT,
        "note": {"type": "string"},
    }, ["ok", "delegation", "note"]),
    # RAA-F computer controller (computer_control.perform_action
    # return dicts: ok/action/summary + per-action extras).
    "computer_screen": _schema({
        "ok": {"const": True}, "action": {"type": "string"},
        "summary": {"type": "string"},
    }, ["ok", "action", "summary"]),
    "computer_screenshot": _schema({
        "ok": {"const": True}, "action": {"type": "string"},
        "summary": {"type": "string"},
    }, ["ok", "action", "summary"]),
    "computer_move": _schema({
        "ok": {"const": True}, "action": {"type": "string"},
        "summary": {"type": "string"},
    }, ["ok", "action", "summary"]),
    "computer_click": _schema({
        "ok": {"const": True}, "action": {"type": "string"},
        "summary": {"type": "string"},
    }, ["ok", "action", "summary"]),
    "computer_scroll": _schema({
        "ok": {"const": True}, "action": {"type": "string"},
        "summary": {"type": "string"},
    }, ["ok", "action", "summary"]),
    "computer_drag": _schema({
        "ok": {"const": True}, "action": {"type": "string"},
        "summary": {"type": "string"},
    }, ["ok", "action", "summary"]),
    "computer_type": _schema({
        "ok": {"const": True}, "action": {"type": "string"},
        "summary": {"type": "string"},
    }, ["ok", "action", "summary"]),
    "computer_keys": _schema({
        "ok": {"const": True}, "action": {"type": "string"},
        "summary": {"type": "string"},
    }, ["ok", "action", "summary"]),
    "computer_open_app": _schema({
        "ok": {"const": True}, "action": {"type": "string"},
        "summary": {"type": "string"},
    }, ["ok", "action", "summary"]),
    "computer_focus_window": _schema({
        "ok": {"const": True}, "action": {"type": "string"},
        "summary": {"type": "string"},
    }, ["ok", "action", "summary"]),
    "computer_stop": _schema({
        "ok": {"const": True}, "message": {"type": "string"},
    }, ["ok", "message"]),
    # P47-SURFACE-SETTINGS (tools/surface_tools.py return dicts).
    "open_surface": _schema({
        "ok": {"const": True}, "surface_id": {"type": "string"},
        "title": {"type": "string"}, "message": {"type": "string"},
        "visible_action": _TOOL_RESULT,
    }, ["ok", "surface_id", "title", "visible_action"]),
    "list_surface_actions": _schema({
        "ok": {"const": True},
        "surfaces": {"type": "array"}, "actions": {"type": "array"},
        "surface_id": {"type": "string"},
    }, ["ok"]),
    "get_setting": _schema({
        "ok": {"const": True}, "key": {"type": "string"},
        "message": {"type": "string"},
    }, ["ok", "key", "value"]),
    "set_setting": _schema({
        "ok": {"const": True}, "key": {"type": "string"},
        "message": {"type": "string"},
        "visible_action": _TOOL_RESULT, "undo_action": _TOOL_RESULT,
    }, ["ok", "key", "value", "previous_value", "visible_action"]),
    "switch_model": _schema({
        "ok": {"const": True}, "model_id": {"type": "string"},
        "model_name": {"type": "string"},
        "message": {"type": "string"},
        "visible_action": _TOOL_RESULT, "undo_action": _TOOL_RESULT,
    }, ["ok", "model_id", "model_name", "visible_action"]),
    # P48-UNDO journal tools.
    "list_undoable": _schema({
        "ok": {"const": True},
        "entries": {"type": "array", "items": _TOOL_RESULT},
        "count": {"type": "integer"}, "message": {"type": "string"},
    }, ["ok", "entries", "count", "message"]),
    "undo_action": _schema({
        "ok": {"const": True}, "id": {"type": "string"},
        "label": {"type": "string"}, "message": {"type": "string"},
        "visible_action": _TOOL_RESULT,
    }, ["ok", "id", "message"]),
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
