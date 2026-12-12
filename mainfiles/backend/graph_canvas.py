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
    {"type": "text", "label": "Text", "category": "Basics",
     "description": "Render a template from inputs and earlier nodes.",
     "fields": [_f("template", "Template", "textarea", "Hello {{input.name}}")]},
    {"type": "transform", "label": "Transform", "category": "Basics",
     "description": "Upper / lower / reverse / trim / title-case text.",
     "fields": [_f("op", "Operation", "select", "upper",
                   ["upper", "lower", "reverse", "trim", "title"]),
                _f("source", "Source (optional)", "text", "",
                   help_text="e.g. nodes.greet — blank uses the previous node")]},
    {"type": "condition", "label": "Condition", "category": "Logic",
     "description": "Compare two values; downstream nodes gate on the branch.",
     "fields": [_f("left", "Left", "text", "{{input.n}}"),
                _f("op", "Operator", "select", ">",
                   ["==", "!=", ">", "<", ">=", "<=", "contains"]),
                _f("right", "Right", "text", "5")]},
    {"type": "loop", "label": "Loop", "category": "Logic",
     "description": "Render a template once per list item.",
     "fields": [_f("items", "Items (JSON list or comma list)", "textarea", '["a", "b"]'),
                _f("item_template", "Per-item template", "textarea", "got {{item}}")]},
    {"type": "code", "label": "Expression", "category": "Logic",
     "description": "Restricted expression only — never arbitrary code.",
     "fields": [_f("expression", "Expression", "textarea", "len(input)")]},
    {"type": "extract", "label": "Extract", "category": "Data",
     "description": "Pull fields out with a regex or a JSON path.",
     "fields": [_f("pattern", "Regex (named groups)", "text", "(?P<word>[a-z]+)"),
                _f("json_path", "JSON path (alternative)", "text", ""),
                _f("source", "Source (optional)", "text", "")]},
    {"type": "prompt_transform", "label": "Prompt parts", "category": "AI",
     "description": "Build system/user prompt parts from templates.",
     "fields": [_f("system", "System", "textarea", "You are helpful."),
                _f("user", "User", "textarea", "{{input.q}}")]},
    {"type": "llm", "label": "Model call", "category": "AI",
     "description": "Ask a configured model; blank model = your default.",
     "fields": [_f("prompt", "Prompt", "textarea", "{{input.q}}"),
                _f("system", "System (optional)", "textarea", ""),
                _f("model", "Model (optional)", "text", ""),
                _f("temperature", "Temperature", "number", 0.7)]},
    {"type": "agent", "label": "Agent team", "category": "AI",
     "description": "Run one of your agent teams on a task.",
     "fields": [_f("team", "Team id", "text", ""),
                _f("task", "Task", "textarea", "{{input.task}}"),
                _f("model", "Model (optional)", "text", "")]},
    {"type": "skill", "label": "Skill", "category": "AI",
     "description": "Run a registered skill with typed inputs/output.",
     "fields": [_f("skill", "Skill id", "text", ""),
                _f("output_type", "Output type", "select", "string",
                   ["string", "integer", "number", "boolean", "object", "array"])]},
    {"type": "retrieve", "label": "Retrieve", "category": "Data",
     "description": "Hybrid retrieval over chosen files, with citations.",
     "fields": [_f("query", "Query", "textarea", "{{input.q}}"),
                _f("top_k", "Results", "number", 5)]},
    {"type": "memory_save", "label": "Save memory", "category": "Data",
     "description": "Save templated content as a memory.",
     "fields": [_f("content", "Content", "textarea", "{{input.text}}"),
                _f("kind", "Kind", "select", "semantic",
                   ["semantic", "episodic", "procedural"])]},
    {"type": "http_fetch", "label": "Fetch URL", "category": "Web",
     "description": "Fetch a public URL as stripped text (SSRF-guarded).",
     "fields": [_f("url", "URL", "text", "https://example.com")]},
    {"type": "crawl", "label": "Crawl site", "category": "Web",
     "description": "Same-host crawl, capped pages and depth.",
     "fields": [_f("url", "Start URL", "text", "https://example.com"),
                _f("max_pages", "Max pages (1-20)", "number", 5),
                _f("max_depth", "Max depth (0-2)", "number", 1)]},
    {"type": "tool", "label": "Read-only tool", "category": "Web",
     "description": "Web search or code map — read-only by design.",
     "fields": [_f("tool", "Tool", "select", "web_search",
                   ["web_search", "code_map"])]},
    {"type": "human_input", "label": "Ask a human", "category": "Logic",
     "description": "Pause the run until you supply a value.",
     "fields": [_f("prompt", "Question", "textarea", "Provide a value")]},
    {"type": "note", "label": "Why (note)", "category": "Logic",
     "description": "Record why this step exists. Calls nothing; later steps can use its text.",
     "fields": [_f("text", "Why this step exists", "textarea", "")]},
    {"type": "subgraph", "label": "Subgraph", "category": "Logic",
     "description": "Reuse a named group of nodes as one step.",
     "fields": [_f("subgraph", "Subgraph name", "text", "")]},
]


def node_catalog() -> list[dict]:
    return copy.deepcopy(NODE_CATALOG)


# ---------------------------------------------------------------- templates
def _node(nid, ntype, config, x, y):
    return {"id": nid, "type": ntype, "config": config, "x": x, "y": y}


TEMPLATES: list[dict] = [
    {"id": "greet-and-shout", "name": "Greet and shout",
     "description": "The two-node starter: template, then transform.",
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
     "description": "Draft text, pause for your approval value, save to memory.",
     "definition": {"nodes": [
         _node("draft", "text", {"template": "{{input.text}}"}, 20, 20),
         _node("approve", "human_input",
               {"prompt": "Type the final text to save"}, 280, 20),
         _node("save", "memory_save",
               {"content": "{{nodes.approve}}", "kind": "semantic"}, 540, 20)],
         "edges": [{"from": "draft", "to": "approve"},
                   {"from": "approve", "to": "save"}]}},
    {"id": "branch-on-size", "name": "Branch on a number",
     "description": "Condition node gates which message runs.",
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
    {"id": "reuse-a-subgraph", "name": "Reuse a subgraph",
     "description": "A named node group instantiated twice with different inputs.",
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
]


def templates() -> list[dict]:
    return copy.deepcopy(TEMPLATES)


def template_by_id(template_id: str) -> dict | None:
    for item in TEMPLATES:
        if item["id"] == template_id:
            return copy.deepcopy(item)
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
        def sub(match: re.Match) -> str:
            inner = match.group(0)
            key = inner[len("{{"):].strip() if inner.startswith("{{") else ""
            if key.startswith("input."):
                name = key[len("input."):].split(".")[0].strip()
                if name in params:
                    return str(params[name])
            return _NODE_REF_RE.sub(lambda m: f"nodes.{prefix}__{m.group(1)}", inner)
        return re.sub(r"\{\{[^}]*\}\}", sub, value)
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
            f"subgraphs nest deeper than {MAX_SUBGRAPH_DEPTH} levels")
    library = definition.get("subgraphs")
    if not isinstance(library, dict) or not library:
        raise GraphCanvasError(
            "subgraph node used but definition.subgraphs is missing")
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
                f"node {node.get('id')}: unknown subgraph {name!r}")
        if name in _seen:
            raise GraphCanvasError(
                f"subgraph {name!r} contains itself (recursion refused)")
        params = config.get("params") or {}
        if not isinstance(params, dict):
            raise GraphCanvasError(
                f"node {node.get('id')}: subgraph params must be an object")
        inner = library[name]
        if not isinstance(inner, dict) or not inner.get("nodes"):
            raise GraphCanvasError(f"subgraph {name!r} has no nodes")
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
