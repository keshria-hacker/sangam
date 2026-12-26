"""Graph-canvas layer over the workflow engine (Phase 7, P7-15).

Ideas only, adapted from visual node-graph tools (see
THIRD_PARTY_NOTICES.md): a typed node catalogue the canvas can render
as forms, starter templates, reusable subgraphs that compile down to
the existing flat DAG engine, and an adapter lane for a graph server
the user runs themselves (submit a prompt graph, poll its history).
No third-party code, no bundled engine, no model zoo: when no server
is configured the lane says so honestly and nothing is faked.

Subgraph model: ``definition.subgraphs`` maps a name to
``{"nodes": [...], "edges": [...]}`` and a node of type ``subgraph``
with ``config: {"subgraph": name, "params": {key: template}}``
instantiates it. ``expand_definition`` flattens instances into
prefixed nodes (``<instance>__<inner>``) so the existing engine —
validation, fingerprints, partial re-execution, checkpoints — runs
them unchanged. Incoming edges land on inner entry nodes (no inner
incoming edge); outgoing edges leave from inner exit nodes. Inner
``{{nodes.x}}`` references are re-prefixed; inner ``{{input.key}}``
references whose key is in ``params`` are replaced by the param
template (which may reference outer inputs/nodes). Nesting is
allowed to a bounded depth; a subgraph that (transitively) contains
itself is refused, never recursed forever.
"""

from __future__ import annotations

import copy
import json
import re
import uuid
from typing import Any


from .http_client import async_client  # P9-PERF: shared SSL context

MAX_SUBGRAPH_DEPTH = 4
MAX_EXTERNAL_NODES = 200
MAX_EXTERNAL_BYTES = 262_144


class GraphCanvasError(ValueError):
    """Canvas-layer validation failure; message is safe to return."""


# ---------------------------------------------------------------- catalogue
# One entry per engine node type: what the canvas palette shows and
# which config fields it renders as a form (JSON stays available as
# the advanced view). Field kinds: text | textarea | number | select.
def _f(name, label, kind="text", default="", options=None, help_text=""):  # noqa: PLR0913,PLR0917 — catalogue field builder
    field = {"name": name, "label": label, "kind": kind,
             "default": default, "help": help_text}
    if options:
        field["options"] = options
    return field


NODE_CATALOG: list[dict] = [
    {"type": "text", "label": "Text", "category": "Data",
     "description": "Write text using values from earlier steps.",
     "fields": [_f("template", "Template", "textarea", "Hello {{input.name}}")]},
    {"type": "transform", "label": "Transform", "category": "Data",
     "description": "Upper / lower / reverse / trim / title-case text.",
     "fields": [_f("op", "Operation", "select", "upper",
                   ["upper", "lower", "reverse", "trim", "title"]),
                _f("source", "Source (optional)", "text", "",
                   help_text="e.g. nodes.greet — blank uses the previous node")]},
    {"type": "condition", "label": "Condition", "category": "Decide",
     "description": "Compare two values and choose which path runs next.",
     "fields": [_f("left", "Left", "text", "{{input.n}}"),
                _f("op", "Operator", "select", ">",
                   ["==", "!=", ">", "<", ">=", "<=", "contains"]),
                _f("right", "Right", "text", "5")]},
    {"type": "loop", "label": "Loop", "category": "Decide",
     "description": "Repeat a piece of text once for each item in a list.",
     "fields": [_f("items", "Items (JSON list or comma list)", "textarea", '["a", "b"]'),
                _f("item_template", "Per-item template", "textarea", "got {{item}}")]},
    {"type": "code", "label": "Expression", "category": "Decide",
     "description": "A small safe calculation — never full code.",
     "fields": [_f("expression", "Expression", "textarea", "len(input)")]},
    {"type": "extract", "label": "Extract", "category": "Data",
     "description": "Pull one piece out of text or data (advanced patterns).",
     "fields": [_f("pattern", "Regex (named groups)", "text", "(?P<word>[a-z]+)"),
                _f("json_path", "JSON path (alternative)", "text", ""),
                _f("source", "Source (optional)", "text", "")]},
    {"type": "prompt_transform", "label": "Prompt parts", "category": "Think (AI)",
     "description": "Prepare the instruction and question for a model.",
     "fields": [_f("system", "System", "textarea", "You are helpful."),
                _f("user", "User", "textarea", "{{input.q}}")]},
    {"type": "llm", "label": "Model call", "category": "Think (AI)",
     "description": "Ask a configured model; blank model = your default.",
     "fields": [_f("prompt", "Prompt", "textarea", "{{input.q}}"),
                _f("system", "System (optional)", "textarea", ""),
                _f("model", "Model (optional)", "text", ""),
                _f("temperature", "Temperature", "number", 0.7),
                _f("output_format", "Answer as", "select", "text",
                   ["text", "json"])]},
    {"type": "agent", "label": "Agent team", "category": "Think (AI)",
     "description": "Run one of your agent teams on a task.",
     "fields": [_f("team", "Team id", "text", ""),
                _f("task", "Task", "textarea", "{{input.task}}"),
                _f("model", "Model (optional)", "text", "")]},
    {"type": "skill", "label": "Skill", "category": "Think (AI)",
     "description": "Run one of your saved skills.",
     "fields": [_f("skill", "Skill id", "text", ""),
                _f("output_type", "Output type", "select", "string",
                   ["string", "integer", "number", "boolean", "object", "array"])]},
    {"type": "retrieve", "label": "Retrieve", "category": "Data",
     "description": "Search your chosen files and show where answers came from.",
     "fields": [_f("query", "Query", "textarea", "{{input.q}}"),
                _f("top_k", "Results", "number", 5)]},
    {"type": "memory_save", "label": "Save memory", "category": "Data",
     "description": "Save text as a memory Sangam can recall later.",
     "fields": [_f("content", "Content", "textarea", "{{input.text}}"),
                _f("kind", "Kind", "select", "semantic",
                   ["semantic", "episodic", "procedural"])]},
    {"type": "http_fetch", "label": "Fetch URL", "category": "Do",
     "description": "Read a public web page as plain text. Private addresses are refused.",
     "fields": [_f("url", "URL", "text", "https://example.com")]},
    {"type": "web_extract", "label": "Read a web page", "category": "Do",
     "description": "Read one public page as clean text with its title, headings, links and tables. Private addresses are refused.",
     "fields": [_f("url", "URL", "text", "https://example.com/article")]},
    {"type": "crawl", "label": "Crawl site", "category": "Do",
     "description": "Read a few pages from one website, with safe limits.",
     "fields": [_f("url", "Start URL", "text", "https://example.com"),
                _f("max_pages", "Max pages (1-20)", "number", 5),
                _f("max_depth", "Max depth (0-2)", "number", 1)]},
    {"type": "tool", "label": "Read-only tool", "category": "Do",
     "description": "Search the web or map code — it can only look, never change.",
     "fields": [_f("tool", "Tool", "select", "web_search",
                   ["web_search", "code_map"])]},
    {"type": "human_input", "label": "Ask a human", "category": "Decide",
     "description": "Pause the run until you supply a value.",
     "fields": [_f("prompt", "Question", "textarea", "Provide a value")]},
    {"type": "note", "label": "Why (note)", "category": "Decide",
     "description": "Record why this step exists. Calls nothing; later steps can use its text.",
     "fields": [_f("text", "Why this step exists", "textarea", "")]},
    # --- P9-AUTO builder library (plain language first) ---
    {"type": "trigger", "label": "Start", "category": "Start",
     "description": "How this automation begins: by hand, on a schedule, new email, calendar, file change, chat, a form, or a web link (webhook).",
     "fields": [_f("kind", "Start when", "select", "manual",
                   ["manual", "schedule", "webhook", "email", "calendar",
                    "file", "chat", "form"]),
                _f("path", "File or folder (for file start)", "text", "")]},
    {"type": "set_data", "label": "Set data", "category": "Data",
     "description": "Make named values later steps can use.",
     "fields": [_f("fields", "Fields (JSON)", "textarea",
                   '{"name": "{{input.name}}"}')]},
    {"type": "switch", "label": "Choose a path", "category": "Decide",
     "description": "Pick a named path by value; later steps run only on their path.",
     "fields": [_f("value", "Value", "text", "{{input.kind}}"),
                _f("cases", "Cases (JSON list)", "textarea",
                   '[{"equals": "a", "label": "path-a"}]'),
                _f("default", "Otherwise", "text", "other")]},
    {"type": "merge", "label": "Bring together", "category": "Decide",
     "description": "Collect everything wired into this step into one value.",
     "fields": [_f("from", "Only these steps (optional)", "text", "")]},
    {"type": "split", "label": "Split a list", "category": "Data",
     "description": "Turn a list into items + count for later steps.",
     "fields": [_f("source", "List (e.g. input.tags)", "text", "input.items")]},
    {"type": "wait", "label": "Wait", "category": "Decide",
     "description": "Pause for a few seconds (up to 60), or until a time within the next minute.",
     "fields": [_f("seconds", "Seconds", "number", 5),
                _f("until", "Or wait until (ISO time, optional)", "text", "")]},
    {"type": "http_request", "label": "Call a website / API", "category": "Do",
     "description": "Call a website or service. Saved keys stay hidden — name one and Sangam uses it for you.",
     "fields": [_f("method", "Method", "select", "GET",
                   ["GET", "POST", "PUT", "PATCH", "DELETE"]),
                _f("url", "URL", "text", "https://example.com"),
                _f("body", "Body (optional)", "textarea", ""),
                _f("integration_id", "Saved credential id (optional)", "text", "")]},
    {"type": "notify", "label": "Tell me", "category": "Send",
     "description": "Notify you: in Sangam, push to your phone, or a webhook you choose.",
     "fields": [_f("channel", "Where", "select", "inbox",
                   ["inbox", "gotify", "ntfy", "webhook"]),
                _f("title", "Title", "text", "Automation"),
                _f("message", "Message", "textarea", "{{input.text}}"),
                _f("url", "Webhook / topic URL (if needed)", "text", "")]},
    {"type": "calendar_create", "label": "Add calendar event", "category": "Do",
     "description": "Create an event on your calendar.",
     "fields": [_f("title", "Title", "text", "{{input.title}}"),
                _f("starts_at", "Starts (ISO time)", "text", "{{input.starts_at}}"),
                _f("ends_at", "Ends (optional)", "text", ""),
                _f("location", "Where (optional)", "text", "")]},
    {"type": "note_create", "label": "Make a note", "category": "Do",
     "description": "Save a note you can read later.",
     "fields": [_f("title", "Title", "text", "{{input.title}}"),
                _f("body", "Note", "textarea", "{{input.text}}")]},
    {"type": "email", "label": "Email", "category": "Send",
     "description": "Write an email draft, or send it — sending needs the confirm tick below, so it never sends by accident.",
     "fields": [_f("to", "To", "text", ""),
                _f("subject", "Subject", "text", "{{input.subject}}"),
                _f("body", "Message", "textarea", "{{input.text}}"),
                _f("mode", "Draft or send", "select", "draft",
                   ["draft", "send"]),
                _f("confirm_send",
                   "Yes — when this workflow runs, send this email by itself",
                   "checkbox", False)]},
    {"type": "diagram", "label": "Make a diagram", "category": "Do",
     "description": "Check and keep a diagram you describe in text.",
     "fields": [_f("source", "Diagram text", "textarea", "graph TD\n A-->B")]},
    {"type": "file_read", "label": "Read a file", "category": "Data",
     "description": "Read a text file from your Sangam workspace.",
     "fields": [_f("path", "File path in workspace", "text", "notes.txt")]},
    {"type": "file_write", "label": "Write a file", "category": "Do",
     "description": "Write a text file in your Sangam workspace.",
     "fields": [_f("path", "File path in workspace", "text", "out.txt"),
                _f("content", "Content", "textarea", "{{input.text}}")]},
    {"type": "knowledge_search", "label": "Search my knowledge", "category": "Data",
     "description": "Search your saved memories, or chosen files with citations.",
     "fields": [_f("query", "Search for", "textarea", "{{input.q}}"),
                _f("top_k", "Results", "number", 5)]},
    {"type": "image_generate", "label": "Make an image", "category": "Think (AI)",
     "description": "Make an image with your image setup. Says so honestly when none is set up.",
     "fields": [_f("prompt", "Describe the image", "textarea", "{{input.prompt}}")]},
    {"type": "voice_speak", "label": "Speak (voice)", "category": "Send",
     "description": "Read text aloud with your voice setup. Says so honestly when none is set up.",
     "fields": [_f("text", "Say this", "textarea", "{{input.text}}")]},
    # --- P10-AUTO depth steps (plain language first) ---
    {"type": "data_transform", "label": "Clean up a list", "category": "Data",
     "description": "Filter, sort, remove duplicates, keep fields, or add up a list from an earlier step.",
     "fields": [_f("source", "List (e.g. nodes.rows.items)", "text", "input.items"),
                _f("op", "Do what", "select", "filter",
                   ["filter", "sort", "dedupe", "pick", "pluck",
                    "aggregate", "limit", "reverse"]),
                _f("field", "Field (if needed)", "text", ""),
                _f("compare", "Keep when field is", "select", "==",
                   ["==", "!=", ">", "<", ">=", "<=", "contains"]),
                _f("value", "Compare with", "text", ""),
                _f("fn", "Add up how (aggregate)", "select", "sum",
                   ["sum", "avg", "min", "max", "count"])]},
    {"type": "date_time", "label": "Date and time", "category": "Data",
     "description": "Today's date, or a date moved by days/hours — for titles, files and reminders.",
     "fields": [_f("op", "Do what", "select", "now", ["now", "add", "format"]),
                _f("value", "Date (blank = now)", "text", ""),
                _f("days", "Add days", "number", 0),
                _f("hours", "Add hours", "number", 0)]},
    {"type": "file_list", "label": "List files", "category": "Data",
     "description": "List files in a folder of your Sangam workspace.",
     "fields": [_f("path", "Folder in workspace", "text", "."),
                _f("pattern", "Name pattern", "text", "*")]},
    {"type": "file_append", "label": "Add to a file", "category": "Do",
     "description": "Add a line to the end of a text file in your workspace (a running log).",
     "fields": [_f("path", "File path in workspace", "text", "log.txt"),
                _f("content", "Add this", "textarea", "{{input.text}}\n")]},
    {"type": "calendar_list", "label": "My calendar", "category": "Data",
     "description": "Your upcoming calendar events, soonest first.",
     "fields": [_f("days_ahead", "Look ahead (days)", "number", 7),
                _f("limit", "At most", "number", 20)]},
    {"type": "note_search", "label": "Find my notes", "category": "Data",
     "description": "Search your own notes by word; blank means your latest notes.",
     "fields": [_f("query", "Search for", "text", ""),
                _f("limit", "At most", "number", 20)]},
    {"type": "email_list", "label": "My inbox", "category": "Data",
     "description": "Recent email subjects and senders from your inbox. Bodies stay in your inbox.",
     "fields": [_f("query", "Search subject/sender", "text", ""),
                _f("limit", "At most", "number", 20)]},
    {"type": "email_draft", "label": "Write an email draft", "category": "Send",
     "description": "Writes a draft in your inbox and never sends it — you review and send it yourself.",
     "fields": [_f("to", "To", "text", ""),
                _f("subject", "Subject", "text", "{{input.subject}}"),
                _f("body", "Message", "textarea", "{{input.text}}")]},
    {"type": "task_create", "label": "Add a task", "category": "Do",
     "description": "Add a task to your task list.",
     "fields": [_f("title", "Task", "text", "{{input.title}}"),
                _f("description", "Details (optional)", "textarea", ""),
                _f("priority", "Priority", "select", "medium",
                   ["low", "medium", "high"])]},
    {"type": "task_list", "label": "My tasks", "category": "Data",
     "description": "Your tasks, latest first. Optionally only one status.",
     "fields": [_f("status", "Only this status (optional)", "text", ""),
                _f("limit", "At most", "number", 20)]},
    {"type": "workflow", "label": "Run another workflow",
     "category": "Do",
     "description": "Run one of your other saved workflows as this step, so a shared flow lives in one place. Its results are under this step's outputs.",
     "fields": [_f("workflow_id", "Saved workflow id", "text", "")]},
    {"type": "subgraph", "label": "Subgraph", "category": "Decide",
     "description": "Reuse a saved group of steps as one step.",
     "fields": [_f("subgraph", "Subgraph name", "text", "")]},
]


# P11-PALETTE: plain-language search synonyms per step type, so the
# palette search finds a step by the word a beginner would type
# ("mail", "sleep", "picture") as well as by label/description/type.
# Every catalogue type must have an entry (pinned by tests).
NODE_KEYWORDS: dict[str, list[str]] = {
    "text": ["message", "words", "template", "write text"],
    "transform": ["uppercase", "lowercase", "capitalise", "trim", "reverse text"],
    "condition": ["if", "compare", "branch", "check", "gate"],
    "loop": ["repeat", "each", "for each", "iterate", "list items"],
    "code": ["expression", "calculate", "formula", "maths"],
    "extract": ["regex", "json path", "pull out", "parse", "find in text"],
    "prompt_transform": ["prompt", "system prompt", "instructions"],
    "llm": ["ai", "model", "ask ai", "chat", "generate text", "summarise"],
    "agent": ["ai team", "agents", "delegate"],
    "skill": ["skill", "registered skill"],
    "retrieve": ["search files", "documents", "citations", "rag"],
    "memory_save": ["remember", "save memory", "store"],
    "http_fetch": ["web page", "download page", "url", "website text"],
    "web_extract": ["read page", "article", "extract", "clean text",
                    "link", "url", "markdown"],
    "crawl": ["website", "spider", "pages", "scrape"],
    "tool": ["web search", "search web", "code map"],
    "human_input": ["ask me", "approval", "pause", "human", "confirm"],
    "note": ["comment", "why", "explain step"],
    "trigger": ["start", "begin", "schedule", "webhook", "when", "form"],
    "set_data": ["variable", "value", "fields", "set"],
    "switch": ["choose", "path", "branch", "cases", "route"],
    "merge": ["combine", "join", "collect", "together"],
    "split": ["list", "items", "separate"],
    "wait": ["sleep", "pause", "delay", "seconds"],
    "http_request": ["api", "http", "request", "post", "get", "webhook call"],
    "notify": ["tell me", "notification", "alert", "push", "message me"],
    "calendar_create": ["event", "meeting", "appointment", "schedule event"],
    "note_create": ["note", "write note", "save note"],
    "email": ["mail", "send email", "message"],
    "diagram": ["chart", "flowchart", "mermaid", "drawing"],
    "file_read": ["open file", "read", "document"],
    "file_write": ["save file", "write", "export"],
    "knowledge_search": ["search memory", "recall", "find knowledge"],
    "image_generate": ["picture", "image", "draw", "photo", "art"],
    "voice_speak": ["speak", "voice", "audio", "say", "tts", "read aloud"],
    "data_transform": ["filter", "sort", "dedupe", "clean list", "sum", "aggregate"],
    "date_time": ["date", "time", "today", "now", "calendar date"],
    "file_list": ["folder", "files", "directory", "list"],
    "file_append": ["log", "append", "add line", "running log"],
    "calendar_list": ["events", "schedule", "upcoming", "agenda"],
    "note_search": ["find notes", "search notes", "my notes"],
    "email_list": ["inbox", "mail", "recent email", "messages"],
    "email_draft": ["mail", "draft", "write email"],
    "task_create": ["todo", "task", "reminder task", "add task"],
    "task_list": ["todo", "tasks", "my tasks", "list tasks"],
    "subgraph": ["group", "reuse", "sub-flow", "nested"],
    "workflow": ["reuse", "another workflow", "saved workflow",
                 "sub-workflow", "run flow"],
}


def node_catalog() -> list[dict]:
    catalog = copy.deepcopy(NODE_CATALOG)
    for entry in catalog:
        entry["keywords"] = list(NODE_KEYWORDS.get(entry["type"], []))
    return catalog


# ---------------------------------------------------------------- templates
def _node(nid, ntype, config, x, y):
    return {"id": nid, "type": ntype, "config": config, "x": x, "y": y}


TEMPLATES: list[dict] = [
    {"id": "greet-and-shout", "name": "Greet and shout",
     "description": "A first try: write a greeting, then make it shout (all capitals).",
     "definition": {"nodes": [
         _node("greet", "text", {"template": "Hello {{input.name}}"}, 20, 20),
         _node("shout", "transform", {"op": "upper"}, 280, 20)],
         "edges": [{"from": "greet", "to": "shout"}],
         "app": {"title": "Greet and shout", "inputs": [
             {"name": "name", "label": "Name", "type": "text", "required": True}]}}},
    {"id": "summarise-page", "name": "Summarise a page",
     "description": "Fetch a URL, then ask your model for a summary.",
     "definition": {"nodes": [
         _node("page", "http_fetch", {"url": "{{input.url}}"}, 20, 20),
         _node("summary", "llm",
               {"prompt": "Summarise in five bullets:\n{{nodes.page}}"}, 280, 20)],
         "edges": [{"from": "page", "to": "summary"}],
         "app": {"title": "Summarise a page", "inputs": [
             {"name": "url", "label": "Page URL", "type": "text", "required": True}]}}},
    {"id": "research-brief", "name": "Research brief",
     "description": "Web search, then a model-written brief with the findings.",
     "definition": {"nodes": [
         _node("search", "tool",
               {"tool": "web_search", "args": {"query": "{{input.topic}}"}}, 20, 20),
         _node("brief", "llm",
               {"prompt": "Write a brief on {{input.topic}} from:\n{{nodes.search}}"},
               280, 20)],
         "edges": [{"from": "search", "to": "brief"}]}},
    {"id": "approve-then-save", "name": "Approve, then save",
     "description": "Draft some text, pause for you to approve the final words, then save it to memory.",
     "definition": {"nodes": [
         _node("draft", "text", {"template": "{{input.text}}"}, 20, 20),
         _node("approve", "human_input",
               {"prompt": "Type the final text to save"}, 280, 20),
         _node("save", "memory_save",
               {"content": "{{nodes.approve}}", "kind": "semantic"}, 540, 20)],
         "edges": [{"from": "draft", "to": "approve"},
                   {"from": "approve", "to": "save"}]}},
    {"id": "branch-on-size", "name": "Branch on a number",
     "description": "Check a number and say whether it is big or small.",
     "definition": {"nodes": [
         _node("check", "condition",
               {"left": "{{input.n}}", "op": ">", "right": "5"}, 20, 90),
         {"id": "big", "type": "text", "x": 280, "y": 20,
          "config": {"template": "{{input.n}} is big"},
          "run_if": "{{nodes.check.value}}"},
         _node("check_small", "condition",
               {"left": "{{input.n}}", "op": "<=", "right": "5"}, 20, 220),
         {"id": "small", "type": "text", "x": 280, "y": 220,
          "config": {"template": "{{input.n}} is small"},
          "run_if": "{{nodes.check_small.value}}"}],
         "edges": [{"from": "check", "to": "big"},
                   {"from": "check_small", "to": "small"}]}},
    {"id": "daily-reminder", "name": "Daily reminder",
     "description": "Tell you one thing every day. After creating it, set Starts on the canvas to choose when it runs by itself.",
     "definition": {"nodes": [
         _node("start", "trigger", {"kind": "schedule"}, 20, 20),
         _node("tell", "notify",
               {"channel": "inbox", "title": "Reminder",
                "message": "Your daily reminder from Sangam."}, 300, 20)],
         "edges": [{"from": "start", "to": "tell"}]}},
    {"id": "webhook-to-notify", "name": "Another app tells me (webhook)",
     "description": "Another app sends a message to your special Sangam web address; you get a notification.",
     "definition": {"nodes": [
         _node("start", "trigger", {"kind": "webhook"}, 20, 20),
         _node("shape", "set_data",
               {"fields": {"message": "{{input.message}}"}}, 300, 20),
         _node("tell", "notify",
               {"channel": "inbox", "title": "Webhook",
                "message": "{{nodes.shape.message}}"}, 580, 20)],
         "edges": [{"from": "start", "to": "shape"},
                   {"from": "shape", "to": "tell"}]}},
    {"id": "form-to-note", "name": "Form becomes a note",
     "description": "Fill a small form; Sangam saves it as a note.",
     "definition": {"nodes": [
         _node("start", "trigger", {"kind": "form"}, 20, 20),
         _node("note", "note_create",
               {"title": "{{input.title}}", "body": "{{input.text}}"},
               300, 20)],
         "edges": [{"from": "start", "to": "note"}],
         "app": {"title": "Quick note", "inputs": [
             {"name": "title", "label": "Title", "type": "text",
              "required": True},
             {"name": "text", "label": "Note", "type": "text",
              "required": True}]}}},
    {"id": "new-email-summary", "name": "New email, summarised",
     "description": "When new email arrives, ask your model for a one-line summary and tell me. Needs a model; the rest works without one.",
     "definition": {"nodes": [
         _node("start", "trigger", {"kind": "email"}, 20, 20),
         _node("sum", "llm",
               {"prompt": "One-line summary of this email subject: "
                          "{{input.subject}} from {{input.sender}}"},
               300, 20),
         _node("tell", "notify",
               {"channel": "inbox", "title": "New email",
                "message": "{{nodes.sum}}"}, 580, 20)],
         "edges": [{"from": "start", "to": "sum"},
                   {"from": "sum", "to": "tell"}]}},
    {"id": "reuse-a-subgraph", "name": "Reuse a group of steps",
     "description": "Make one reusable group of steps and use it twice with different words.",
     "definition": {
         "subgraphs": {"polish": {"nodes": [
             _node("tidy", "transform", {"op": "trim", "source": "input.raw"}, 20, 20),
             _node("title", "transform", {"op": "title", "source": "nodes.tidy"}, 280, 20)],
             "edges": [{"from": "tidy", "to": "title"}]}},
         "nodes": [
             _node("first", "subgraph",
                   {"subgraph": "polish", "params": {"raw": "{{input.one}}"}}, 20, 20),
             _node("second", "subgraph",
                   {"subgraph": "polish", "params": {"raw": "{{input.two}}"}}, 20, 160),
             _node("report", "text",
                   {"template": "{{nodes.first.title}} / {{nodes.second.title}}"},
                   320, 90)],
         "edges": [{"from": "first", "to": "report"},
                   {"from": "second", "to": "report"}]}},
    # --- P10-AUTO plain-language starters (no AI unless said) ---
    {"id": "morning-brief-no-ai", "name": "Morning brief (no AI)",
     "category": "Every day", "needs_ai": False,
     "description": "Your calendar and open tasks, told to you. Works with no model at all — after creating it, set Starts on the canvas to choose when it runs by itself.",
     "definition": {"nodes": [
         _node("start", "trigger", {"kind": "schedule"}, 20, 20),
         _node("events", "calendar_list", {"days_ahead": 1, "limit": 10}, 300, 20),
         _node("tasks", "task_list", {"status": "todo", "limit": 10}, 300, 160),
         _node("tell", "notify",
               {"channel": "inbox", "title": "Good morning",
                "message": "Calendar events today: {{nodes.events.count}}. "
                           "Open tasks: {{nodes.tasks.count}}."}, 580, 90)],
         "edges": [{"from": "start", "to": "events"},
                   {"from": "start", "to": "tasks"},
                   {"from": "events", "to": "tell"},
                   {"from": "tasks", "to": "tell"}]}},
    {"id": "unread-email-draft", "name": "Unread email becomes a draft reply",
     "category": "Email", "needs_ai": False,
     "description": "Lists your unread email and writes a draft reply you review. It never sends anything.",
     "definition": {"nodes": [
         _node("start", "trigger", {"kind": "email"}, 20, 20),
         _node("inbox", "email_list",
               {"unread_only": True, "limit": 5}, 300, 20),
         _node("draft", "email_draft",
               {"to": "{{input.reply_to}}",
                "subject": "Re: {{input.subject}}",
                "body": "Thanks for your email — I will reply properly soon."},
               580, 20)],
         "edges": [{"from": "start", "to": "inbox"},
                   {"from": "inbox", "to": "draft"}],
         "app": {"title": "Draft a reply", "inputs": [
             {"name": "reply_to", "label": "Reply to", "type": "text",
              "required": True},
             {"name": "subject", "label": "Subject", "type": "text",
              "required": True}]}}},
    {"id": "website-check-rescue", "name": "Check a website, rescue on failure",
     "category": "Watch", "needs_ai": False,
     "description": "Check a website, trying again a few times if it does not answer. If it still fails, Sangam tells you instead of just stopping.",
     "definition": {"nodes": [
         _node("start", "trigger", {"kind": "schedule"}, 20, 90),
         {"id": "check", "type": "http_request", "x": 300, "y": 90,
          "config": {"method": "GET", "url": "{{input.url}}"},
          "retries": 3, "retry_delay_seconds": 5, "on_error": "branch"},
         _node("ok", "notify",
               {"channel": "inbox", "title": "Website is up",
                "message": "{{input.url}} answered "
                           "{{nodes.check.status}}."}, 580, 20),
         _node("rescue", "notify",
               {"channel": "inbox", "title": "Website check failed",
                "message": "{{input.url}} did not answer after retries: "
                           "{{nodes.check.error}}"}, 580, 180)],
         "edges": [{"from": "start", "to": "check"},
                   {"from": "check", "to": "ok", "on": "success"},
                   {"from": "check", "to": "rescue", "on": "error"}],
         "app": {"title": "Check a website", "inputs": [
             {"name": "url", "label": "Website URL", "type": "text",
              "required": True}]}}},
    {"id": "weekly-review-note", "name": "Weekly review note",
     "category": "Every week", "needs_ai": False,
     "description": "Your tasks and latest notes gathered into one review note. No model needed.",
     "definition": {"nodes": [
         _node("start", "trigger", {"kind": "schedule"}, 20, 90),
         _node("today", "date_time", {"op": "now"}, 300, 20),
         _node("tasks", "task_list", {"limit": 20}, 300, 160),
         _node("note", "note_create",
               {"title": "Weekly review {{nodes.today.date}}",
                "body": "Tasks on the list: {{nodes.tasks.count}}.\n"
                        "Look back, then plan the week."}, 580, 90)],
         "edges": [{"from": "start", "to": "today"},
                   {"from": "start", "to": "tasks"},
                   {"from": "today", "to": "note"},
                   {"from": "tasks", "to": "note"}]}},
    {"id": "file-list-to-note", "name": "Folder list becomes a note",
     "category": "Files", "needs_ai": False,
     "description": "Lists the files in a workspace folder and saves the list as a note.",
     "definition": {"nodes": [
         _node("start", "trigger", {"kind": "manual"}, 20, 20),
         _node("files", "file_list",
               {"path": "{{input.folder}}", "pattern": "*"}, 300, 20),
         _node("note", "note_create",
               {"title": "Files in {{input.folder}}",
                "body": "Files found: {{nodes.files.count}}\n"
                        "{{nodes.files.files}}"}, 580, 20)],
         "edges": [{"from": "start", "to": "files"},
                   {"from": "files", "to": "note"}],
         "app": {"title": "List a folder", "inputs": [
             {"name": "folder", "label": "Folder in workspace",
              "type": "text", "required": True}]}}},
    {"id": "form-to-task", "name": "Form becomes a task",
     "category": "Every day", "needs_ai": False,
     "description": "Fill a small form; Sangam adds it to your task list.",
     "definition": {"nodes": [
         _node("start", "trigger", {"kind": "form"}, 20, 20),
         _node("task", "task_create",
               {"title": "{{input.title}}",
                "description": "{{input.details}}",
                "priority": "medium"}, 300, 20)],
         "edges": [{"from": "start", "to": "task"}],
         "app": {"title": "Add a task", "inputs": [
             {"name": "title", "label": "Task", "type": "text",
              "required": True},
             {"name": "details", "label": "Details", "type": "text",
              "required": False}]}}},
]


# P10-AUTO gallery metadata for the older starters: a plain category
# and an honest "needs a model" flag, so a beginner can pick a
# no-AI starter first. Newer templates carry these fields directly.
_TEMPLATE_META = {
    "greet-and-shout": ("Start here", False),
    "summarise-page": ("Web", True),
    "research-brief": ("Web", True),
    "approve-then-save": ("Start here", False),
    "branch-on-size": ("Start here", False),
    "daily-reminder": ("Every day", False),
    "webhook-to-notify": ("Watch", False),
    "form-to-note": ("Every day", False),
    "new-email-summary": ("Email", True),
    "reuse-a-subgraph": ("Advanced", False),
}


def _with_gallery_meta(item: dict) -> dict:
    category, needs_ai = _TEMPLATE_META.get(
        item["id"], ("Starters", False))
    item.setdefault("category", category)
    item.setdefault("needs_ai", needs_ai)
    return item


def templates() -> list[dict]:
    return [_with_gallery_meta(item)
            for item in copy.deepcopy(TEMPLATES)]


def template_by_id(template_id: str) -> dict | None:
    for item in TEMPLATES:
        if item["id"] == template_id:
            return _with_gallery_meta(copy.deepcopy(item))
    return None


# ---------------------------------------------------------------- subgraphs
_NODE_REF_RE = re.compile(r"nodes\.([A-Za-z0-9_-]+)")


def _rewrite(value: Any, prefix: str, params: dict) -> Any:
    """Re-prefix inner node refs and substitute param inputs, recursively."""
    if isinstance(value, str):
        bare = re.fullmatch(r"(input|nodes)\.([A-Za-z0-9_-]+)((?:\.[A-Za-z0-9_-]+)*)", value.strip())
        if bare and bare.group(1) == "input" and bare.group(2) in params:
            # Bare path form (transform/extract ``source``): the param
            # template's inner path, when it is a simple {{path}}.
            param = str(params[bare.group(2)]).strip()
            inner = re.fullmatch(r"\{\{\s*([a-zA-Z0-9_.]+)\s*\}\}", param)
            return (inner.group(1) + bare.group(3)) if inner else param
        if bare and bare.group(1) == "nodes":
            return f"nodes.{prefix}__{bare.group(2)}{bare.group(3)}"
        def sub(inner: str) -> str:
            key = inner[len("{{"):].strip() if inner.startswith("{{") else ""
            if key.startswith("input."):
                name = key[len("input."):].split(".")[0].strip()
                if name in params:
                    return str(params[name])
            return _NODE_REF_RE.sub(lambda m: f"nodes.{prefix}__{m.group(1)}", inner)
        # FIX24-SPEED: linear scan for the same {{[^}]*}} tokens the
        # regex matched. The regex backtracked quadratically on
        # unclosed placeholders ("{{" x 8,000 = 16 KB took ~390 ms,
        # x 16,000 ~1.4 s) inside a workflow definition a user can
        # paste. A token is "{{", then no "}" until the closing
        # "}}": if the first "}" after "{{" is single, no token
        # starting at or before it can close (its body would have
        # to cross that "}"), so scanning resumes after it — every
        # character is visited once. Match spans are identical.
        out: list[str] = []
        pos = 0
        while True:
            start = value.find("{{", pos)
            if start == -1:
                out.append(value[pos:])
                break
            close = value.find("}", start + 2)
            if close == -1:
                out.append(value[pos:])
                break
            if close + 1 < len(value) and value[close + 1] == "}":
                out.append(value[pos:start])
                out.append(sub(value[start:close + 2]))
                pos = close + 2
            else:
                out.append(value[pos:close + 1])
                pos = close + 1
        return "".join(out)
    if isinstance(value, dict):
        return {k: _rewrite(v, prefix, params) for k, v in value.items()}
    if isinstance(value, list):
        return [_rewrite(v, prefix, params) for v in value]
    return value


def has_subgraphs(definition: dict) -> bool:
    nodes = definition.get("nodes") if isinstance(definition, dict) else None
    return bool(nodes) and any(
        isinstance(n, dict) and n.get("type") == "subgraph" for n in nodes)


def expand_definition(definition: dict, _depth: int = 0,  # noqa: PLR0912,PLR0915 — one flattening pass, kept together
                      _seen: tuple[str, ...] = ()) -> dict:
    """Flatten subgraph instances into a plain engine definition.

    Definitions without subgraph nodes return unchanged (same object
    shape, ``subgraphs`` key preserved for the canvas). Raises
    GraphCanvasError on unknown/recursive subgraphs or bad shapes;
    the flattened graph still goes through engine validation, so
    cycles created by rewiring are refused there.
    """
    if not isinstance(definition, dict) or not has_subgraphs(definition):
        return definition
    if _depth > MAX_SUBGRAPH_DEPTH:
        raise GraphCanvasError(
            "Grouped steps inside grouped steps can go at "
            f"most {MAX_SUBGRAPH_DEPTH} levels deep.")
    library = definition.get("subgraphs")
    if not isinstance(library, dict) or not library:
        raise GraphCanvasError(
            "A grouped step is used here, but its group "
            "could not be found. Open the workflow in the "
            "builder and save it again.")
    out_nodes: list[dict] = []
    out_edges: list[dict] = []
    # instance id -> (entry ids, exit ids) in flattened space
    instances: dict[str, tuple[list[str], list[str]]] = {}
    for node in definition.get("nodes") or []:
        if not isinstance(node, dict) or node.get("type") != "subgraph":
            out_nodes.append(copy.deepcopy(node))
            continue
        config = node.get("config") or {}
        name = config.get("subgraph")
        if not isinstance(name, str) or name not in library:
            raise GraphCanvasError(
                f"Step '{node.get('id')}' uses a group of "
                "steps Sangam does not know. Replace it "
                "with a group from the list.")
        if name in _seen:
            raise GraphCanvasError(
                "That group of steps contains itself, so "
                "it would never finish. Remove the step "
                "that loops back.")
        params = config.get("params") or {}
        if not isinstance(params, dict):
            raise GraphCanvasError(
                f"The settings for step '{node.get('id')}' "
                "could not be read. Open that step and "
                "save it again.")
        inner = library[name]
        if not isinstance(inner, dict) or not inner.get("nodes"):
            raise GraphCanvasError(
                "That group has no steps in it. Add a "
                "step, or remove the group.")
        # Expand nested instances inside this subgraph first, with the
        # same library visible, then prefix everything by instance id.
        merged = {"nodes": copy.deepcopy(inner.get("nodes") or []),
                  "edges": copy.deepcopy(inner.get("edges") or []),
                  "subgraphs": library}
        flat = expand_definition(merged, _depth + 1, (*_seen, name))
        prefix = str(node.get("id"))
        inner_ids = [n["id"] for n in flat["nodes"]]
        has_incoming = {e["to"] for e in flat["edges"]}
        has_outgoing = {e["from"] for e in flat["edges"]}
        for inner_node in flat["nodes"]:
            cloned = copy.deepcopy(inner_node)
            cloned["id"] = f"{prefix}__{inner_node['id']}"
            cloned["config"] = _rewrite(cloned.get("config") or {}, prefix, params)
            if cloned.get("run_if") is not None:
                cloned["run_if"] = _rewrite(str(cloned["run_if"]), prefix, params)
            if node.get("run_if") is not None and inner_node["id"] not in has_incoming:
                # The instance gate applies at its entries; exits and
                # downstream see skipped/absent output as usual.
                cloned["run_if"] = str(node["run_if"])
            for key in ("retries", "timeout_seconds"):
                if key in node and key not in cloned:
                    cloned[key] = node[key]
            out_nodes.append(cloned)
        for edge in flat["edges"]:
            out_edges.append({"from": f"{prefix}__{edge['from']}",
                              "to": f"{prefix}__{edge['to']}"})
        instances[prefix] = (
            [f"{prefix}__{i}" for i in inner_ids if i not in has_incoming],
            [f"{prefix}__{i}" for i in inner_ids if i not in has_outgoing])
    # Outer references to an instance resolve to its flattened nodes:
    # {{nodes.first.title}} -> {{nodes.first__title}}, and a bare
    # {{nodes.first}} -> its single exit node when there is exactly one.
    def rewrite_outer(value):
        if isinstance(value, str):
            def repl(match):
                inst, inner = match.group(1), match.group(2)
                if inst not in instances:
                    return match.group(0)
                if inner:
                    return f"nodes.{inst}__{inner}"
                exits = instances[inst][1]
                return f"nodes.{exits[0]}" if len(exits) == 1 else match.group(0)
            return re.sub(r"nodes\.([A-Za-z0-9_-]+)(?:\.([A-Za-z0-9_-]+))?", repl, value)
        if isinstance(value, dict):
            return {k: rewrite_outer(v) for k, v in value.items()}
        if isinstance(value, list):
            return [rewrite_outer(v) for v in value]
        return value
    for outer in out_nodes:
        if outer.get("id") in instances:
            continue
        if "__" in str(outer.get("id")) and str(outer.get("id")).split("__")[0] in instances:
            continue
        outer["config"] = rewrite_outer(outer.get("config") or {})
        if outer.get("run_if") is not None:
            outer["run_if"] = rewrite_outer(str(outer["run_if"]))
    for edge in definition.get("edges") or []:
        if not isinstance(edge, dict):
            out_edges.append(copy.deepcopy(edge))
            continue
        sources = instances.get(edge.get("from"), ([edge.get("from")],))[1] \
            if edge.get("from") in instances else [edge.get("from")]
        targets = instances.get(edge.get("to"), (None, [edge.get("to")]))[0] \
            if edge.get("to") in instances else [edge.get("to")]
        for source in sources:
            for target in targets:
                out_edges.append({"from": source, "to": target})
    expanded = {k: copy.deepcopy(v) for k, v in definition.items()
                if k not in ("nodes", "edges")}
    expanded["nodes"] = out_nodes
    expanded["edges"] = out_edges
    return expanded


# ------------------------------------------------------- external graph lane
# A graph server the USER runs (the ComfyUI HTTP shape: POST /prompt,
# GET /history/<id>, GET /system_stats). Sangam never installs or
# bundles it. Only loopback/private/LAN URLs are ever contacted — the
# same local-only rule as the voice engine — so this lane cannot be
# pointed at a public host as an SSRF proxy.
def validate_external_prompt(prompt: Any) -> dict:
    if not isinstance(prompt, dict) or not prompt:
        raise GraphCanvasError("prompt must be a non-empty object of nodes")
    if len(prompt) > MAX_EXTERNAL_NODES:
        raise GraphCanvasError(f"prompt has over {MAX_EXTERNAL_NODES} nodes")
    if len(json.dumps(prompt)) > MAX_EXTERNAL_BYTES:
        raise GraphCanvasError("prompt graph is too large")
    for node_id, node in prompt.items():
        if not isinstance(node, dict) or not isinstance(node.get("class_type"), str) \
                or not node["class_type"].strip():
            raise GraphCanvasError(
                f"prompt node {node_id!r} needs a class_type string")
        if "inputs" in node and not isinstance(node["inputs"], dict):
            raise GraphCanvasError(f"prompt node {node_id!r}: inputs must be an object")
    return prompt


def _client(transport: Any = None):
    return async_client(timeout=10.0, follow_redirects=False,
                             transport=transport)


async def probe_external(base_url: str, transport: Any = None) -> dict:
    """Reachability of the user's graph server; never faked."""
    try:
        async with _client(transport) as client:
            resp = await client.get(f"{base_url}/system_stats")
        if resp.status_code != 200:
            return {"reachable": False,
                    "detail": f"server answered HTTP {resp.status_code}"}
        stats = resp.json()
        devices = stats.get("devices") if isinstance(stats, dict) else None
        return {"reachable": True, "detail": "graph server is answering",
                "devices": [str(d.get("name", "device"))[:80]
                            for d in devices if isinstance(d, dict)][:4]
                if isinstance(devices, list) else []}
    except Exception as exc:  # noqa: BLE001 — reported, not raised
        return {"reachable": False,
                "detail": f"could not reach your graph server ({type(exc).__name__})"}


async def submit_external(base_url: str, prompt: dict,
                          transport: Any = None) -> dict:
    """Queue a prompt graph on the user's server."""
    validate_external_prompt(prompt)
    async with _client(transport) as client:
        resp = await client.post(f"{base_url}/prompt", json={
            "prompt": prompt, "client_id": f"sangam-{uuid.uuid4().hex[:12]}"})
    if resp.status_code != 200:
        raise GraphCanvasError(
            f"graph server refused the prompt (HTTP {resp.status_code}): "
            f"{resp.text[:300]}")
    data = resp.json()
    node_errors = data.get("node_errors") if isinstance(data, dict) else None
    if node_errors:
        raise GraphCanvasError(
            f"graph server reported node errors: {json.dumps(node_errors)[:400]}")
    prompt_id = data.get("prompt_id") if isinstance(data, dict) else None
    if not prompt_id:
        raise GraphCanvasError("graph server returned no prompt_id")
    return {"prompt_id": str(prompt_id), "status": "queued"}


async def poll_external(base_url: str, prompt_id: str,
                        transport: Any = None) -> dict:
    """One poll of a queued prompt: queued/running, done, or failed."""
    async with _client(transport) as client:
        resp = await client.get(f"{base_url}/history/{prompt_id}")
    if resp.status_code != 200:
        raise GraphCanvasError(
            f"graph server history answered HTTP {resp.status_code}")
    data = resp.json()
    entry = data.get(prompt_id) if isinstance(data, dict) else None
    if not isinstance(entry, dict):
        return {"prompt_id": prompt_id, "status": "running", "outputs": {}}
    status = entry.get("status") or {}
    completed = bool(status.get("completed"))
    status_str = str(status.get("status_str") or "")
    outputs: dict[str, list[str]] = {}
    for node_id, out in (entry.get("outputs") or {}).items():
        files: list[str] = []
        if isinstance(out, dict):
            for value in out.values():
                if isinstance(value, list):
                    files.extend(str(v.get("filename"))[:200] for v in value
                                 if isinstance(v, dict) and v.get("filename"))
        if files:
            outputs[str(node_id)] = files[:20]
    if status_str == "error":
        return {"prompt_id": prompt_id, "status": "failed",
                "detail": "graph server reported an execution error",
                "outputs": outputs}
    return {"prompt_id": prompt_id,
            "status": "succeeded" if completed else "running",
            "outputs": outputs}
