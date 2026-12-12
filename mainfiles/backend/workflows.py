"""
workflows.py — Phase 3 (all-in-one plan): visual DAG workflow runtime.

A workflow is a directed acyclic graph of typed nodes. There is no
arbitrary-code node by design (the plan's non-goal: arbitrary
third-party code execution); the closed node set is:

* ``text`` — render a template. ``{{input.<key>}}`` interpolates the
  run input; ``{{nodes.<node_id>}}`` interpolates a previous node's
  output (stringified). Missing keys render as ``""``.
* ``transform`` — ``op`` in {upper, lower, reverse, trim, title} over
  the previous node's output (or the run input's ``text``).
* ``retrieve`` — hybrid retrieval (Phase 2) over ``file_ids`` with
  ``query`` templated like ``text``; output is the list of citations.
* ``memory_save`` — save the templated ``content`` as a memory
  (kind from config, default semantic).
* ``http_fetch`` — fetch a public URL (SSRF-guarded, same guard as
  URL ingestion) and return its stripped text (truncated to 4000 chars).
* Batch 3 nodes: ``llm`` (model call via the provider stream),
  ``agent`` (a team run), ``tool`` (read-only web_search/code_map only),
  ``code`` (restricted expression evaluator — NOT arbitrary code),
  ``condition`` (branch true/false for downstream ``run_if`` gates),
  ``loop`` (render a template per list item), ``crawl`` (same-host BFS,
  SSRF-guarded, capped pages/depth), ``extract`` (regex named groups or
  JSON path), ``prompt_transform`` (render system/user prompt parts).
* Batch 12 node: ``human_input`` — workflow depth-style human-in-the-loop. The
  run pauses with status ``awaiting_input`` when it reaches this node
  without a submitted value, and resumes via the resume endpoint with
  ``human_input: {<node_id>: <value>}`` merged into the run input.
  Resume replays the workflow from its original input (documented
  limitation: non-idempotent nodes, e.g. llm, re-run on resume).
* Skills-cluster node: ``skill`` (SG-0103) — run one registered skill
  with typed inputs (``config.params`` rendered as templates, then
  validated against the skill's declared parameter schema by the
  executor) and a typed output (``config.output_type`` coerces the
  skill's string result; a coercion failure fails the node with a
  dead letter, like any other node failure).
  Any node may carry ``run_if``: a template that must render truthy or
  the node records ``skipped`` (reason run_if false) without failing.

Guarantees, all unit-tested:
* Validation: unique node ids, known types, edges only between known
  nodes, no cycles (Kahn topological sort; a cycle is a 422, not a hang).
* Timeouts: every node runs under ``asyncio.wait_for`` (default 30s,
  per-node ``timeout_seconds`` 1..300).
* Retries: per-node ``retries`` 0..2; a node that fails after its
  retries fails the run, marks every unexecuted node ``skipped``,
  and records the failure (node id, error, attempts) as the run's
  dead letter — the run row is kept, never deleted.
* Idempotency: a run requested with an ``idempotency_key`` that
  already has a finished run for the same workflow returns that run
  without re-executing.
* Replay: re-running a finished run with the same input creates a
  new run row linked via ``replay_of``.
* Scheduling: ``next_run`` is computed with the existing automation
  schedule parser; the scheduler loop in this module (opt-in via
  ``SANGAM_WORKFLOW_SCHEDULER=1``) ticks every 30s and runs due
  enabled workflows. It is off by default so tests never get
  surprise executions.
* Background execution (D-WF-2, SG-0637): manual runs, replays and
  resumes return 202 and execute via Starlette BackgroundTasks
  (``execute_workflow_run_background``); the run row is created
  before the response, so the run is pollable from any workspace
  while it executes. Webhook runs stay synchronous.
* Live status + restart recovery (D-WF-3/D-WF-5, SG-0634/0636):
  ``on_node_done`` is awaited after every node, and the background
  executor persists node results + outputs after each node, so the
  checkpoint is durable mid-run. Startup reconciliation marks runs
  left ``running`` as ``interrupted``; they resume from checkpoint.
* Pause / cancel / redirect (D-WF-4, SG-0635): in-process flags
  (same pattern as media-job cancel, SG-0429) are checked between
  nodes; a pause or cancel takes effect at the next node boundary
  and keeps completed outputs. ``resume_workflow_row`` resumes a
  paused / awaiting_input / failed / interrupted run from its
  checkpoint — succeeded nodes are reused, never re-executed — and
  an ``input_patch`` redirects the remaining nodes' input.
* Audit trail (D-WF-6, SG-0640): every lifecycle transition and
  human decision is recorded as a ``WorkflowRunEvent`` row (actor +
  timestamp); per-node outcomes live in ``node_results_json``.
* Summary (D-WF-8, SG-0645): ``run_summary`` derives
  completed/failed/skipped/awaiting_input/pending counts from the
  node results + definition, never stored separately.
"""

from __future__ import annotations

import hashlib

import asyncio
import json
import json as _json

from .http_client import async_client  # P9-PERF: shared SSL context
from .jsonutil import loads_or
import os
import re
import uuid
from datetime import datetime, UTC
from typing import Any

NODE_TYPES = {"text", "transform", "retrieve", "memory_save", "http_fetch",
              # Batch 3 node library (engine unchanged: same validation,
              # timeouts, retries, dead letters, idempotency, replay).
              "llm", "agent", "tool", "code", "condition", "loop",
              "crawl", "extract", "prompt_transform",
              # Batch 12: human-in-the-loop pause node.
              "human_input",
              # Skills cluster (SG-0103): typed skill execution node.
              "skill",
              # P8-LIFE-1: rationale note node (records text, calls nothing).
              "note"}


class HumanInputNeeded(Exception):
    """Raised by a human_input node with no submitted value.

    Carries the node id and prompt so the run layer can record the
    pause (status awaiting_input) instead of a failure.
    """

    def __init__(self, node_id: str, prompt: str):
        super().__init__(f"human input needed at node {node_id}")
        self.node_id = node_id
        self.prompt = prompt
TRANSFORM_OPS = {"upper", "lower", "reverse", "trim", "title"}
# SG-0103: output types a ``skill`` node may declare. The skill's
# result is always a string (model output); the node coerces it to
# the declared type and fails the node on a mismatch.
SKILL_OUTPUT_TYPES = {"string", "integer", "number", "boolean", "object", "array"}


def _coerce_skill_output(node_id: str, value: Any, output_type: str) -> Any:
    """Coerce a skill node's string result to its declared output type.

    Raises WorkflowError on a mismatch (the node fails with a dead
    letter; downstream nodes are skipped by the engine).
    """
    if output_type == "string":
        return value if isinstance(value, str) else str(value)
    text = value if isinstance(value, str) else str(value)
    stripped = text.strip()
    if output_type == "integer":
        try:
            return int(stripped)
        except (TypeError, ValueError):
            try:
                as_float = float(stripped)
            except (TypeError, ValueError) as exc:
                raise WorkflowError(
                    f"skill node {node_id}: output {text!r} is not an integer") from exc
            if not as_float.is_integer():
                raise WorkflowError(
                    f"skill node {node_id}: output {text!r} is not an integer") from None
            return int(as_float)
    if output_type == "number":
        try:
            return float(stripped)
        except (TypeError, ValueError) as exc:
            raise WorkflowError(
                f"skill node {node_id}: output {text!r} is not a number") from exc
    if output_type == "boolean":
        lowered = stripped.lower()
        if lowered in ("true", "1", "yes"):
            return True
        if lowered in ("false", "0", "no"):
            return False
        raise WorkflowError(
            f"skill node {node_id}: output {text!r} is not a boolean")
    if output_type in ("object", "array"):
        try:
            parsed = json.loads(stripped)
        except (ValueError, TypeError) as exc:
            raise WorkflowError(
                f"skill node {node_id}: output is not valid JSON: {exc}") from exc
        want = dict if output_type == "object" else list
        if not isinstance(parsed, want):
            raise WorkflowError(
                f"skill node {node_id}: output is not a JSON {output_type}")
        return parsed
    raise WorkflowError(f"skill node {node_id}: unknown output_type {output_type!r}")
# Tool node allowlist: read-only tools only. Write/execute tools are
# excluded from workflows by design — a non-interactive run must never
# silently write files or run shell commands.
TOOL_NODE_TOOLS = {"web_search", "code_map"}
CONDITION_OPS = {"==", "!=", ">", "<", ">=", "<=", "contains"}
SAFE_BUILTINS = {"len": len, "str": str, "int": int, "float": float,
                 "abs": abs, "min": min, "max": max, "sorted": sorted}
DEFAULT_TIMEOUT_SECONDS = 30
MAX_RETRIES = 2

_TEMPLATE_RE = re.compile(r"\{\{\s*([a-zA-Z0-9_.]+)\s*\}\}")


class WorkflowError(ValueError):
    """Validation or execution failure; message is safe to return."""


def _expanded(definition: dict) -> dict:
    """Flatten subgraph instances (P7-15) for the flat engine.

    A definition without subgraph nodes passes through untouched, so
    every pre-canvas definition behaves exactly as before.
    """
    from .graph_canvas import GraphCanvasError, expand_definition, has_subgraphs

    if not has_subgraphs(definition):
        return definition
    try:
        return expand_definition(definition)
    except GraphCanvasError as exc:
        raise WorkflowError(str(exc)) from exc


def validate_definition(definition: dict) -> list[str]:
    """Validate a workflow definition. Returns node ids in topo order.

    Raises WorkflowError on: non-dict definition, empty/missing nodes,
    duplicate node ids, unknown node type, edge to an unknown node,
    self-edge, or a cycle.
    """
    if not isinstance(definition, dict):
        raise WorkflowError("definition must be an object")
    definition = _expanded(definition)
    nodes = definition.get("nodes")
    if not isinstance(nodes, list) or not nodes:
        raise WorkflowError("definition.nodes must be a non-empty list")
    edges = definition.get("edges", [])
    if not isinstance(edges, list):
        raise WorkflowError("definition.edges must be a list")
    seen: set[str] = set()
    by_id: dict[str, dict] = {}
    for node in nodes:
        if not isinstance(node, dict) or not isinstance(node.get("id"), str) or not node["id"].strip():
            raise WorkflowError("every node needs a non-empty string id")
        if node["id"] in seen:
            raise WorkflowError(f"duplicate node id: {node['id']}")
        if not isinstance(node.get("type"), str) or node["type"] not in NODE_TYPES:
            raise WorkflowError(f"unknown node type: {node.get('type')!r}")
        config = node.get("config", {})
        if not isinstance(config, dict):
            raise WorkflowError(f"node {node['id']}: config must be an object")
        retries = node.get("retries", 0)
        if not isinstance(retries, int) or not 0 <= retries <= MAX_RETRIES:
            raise WorkflowError(f"node {node['id']}: retries must be 0..{MAX_RETRIES}")
        timeout = node.get("timeout_seconds", DEFAULT_TIMEOUT_SECONDS)
        if not isinstance(timeout, (int, float)) or not 1 <= timeout <= 300:
            raise WorkflowError(f"node {node['id']}: timeout_seconds must be 1..300")
        if node["type"] == "transform" and (
            not isinstance(config.get("op"), str) or config["op"] not in TRANSFORM_OPS
        ):
            raise WorkflowError(f"node {node['id']}: transform op must be one of {sorted(TRANSFORM_OPS)}")
        _validate_new_node(node)
        seen.add(node["id"])
        by_id[node["id"]] = node
    indegree: dict[str, int] = {nid: 0 for nid in seen}
    outgoing: dict[str, list[str]] = {nid: [] for nid in seen}
    for edge in edges:
        if not isinstance(edge, dict) or not all(isinstance(edge.get(key), str) for key in ("from", "to")):
            raise WorkflowError("every edge needs 'from' and 'to'")
        if edge["from"] not in seen or edge["to"] not in seen:
            raise WorkflowError(f"edge references unknown node: {edge}")
        if edge["from"] == edge["to"]:
            raise WorkflowError(f"self-edge on node {edge['from']}")
        outgoing[edge["from"]].append(edge["to"])
        indegree[edge["to"]] += 1
    # Kahn's algorithm; leftover indegree > 0 means a cycle.
    queue = [nid for nid in by_id if indegree[nid] == 0]
    order: list[str] = []
    while queue:
        nid = queue.pop(0)
        order.append(nid)
        for nxt in outgoing[nid]:
            indegree[nxt] -= 1
            if indegree[nxt] == 0:
                queue.append(nxt)
    if len(order) != len(seen):
        raise WorkflowError("definition contains a cycle")
    return order


def _lookup(path: str, context: dict) -> Any:
    cur: Any = context
    for part in path.split("."):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        else:
            return ""
    return cur


def render_template(template: str, run_input: dict, node_outputs: dict,
                    extra: dict | None = None) -> str:
    """Render ``{{input.x}}`` / ``{{nodes.<id>}}`` placeholders.

    ``extra`` adds top-level names (used by the loop node for
    ``{{item}}`` / ``{{item_index}}``).
    """
    context = {"input": run_input, "nodes": node_outputs, **(extra or {})}

    def _replace(match: re.Match) -> str:
        value = _lookup(match.group(1), context)
        if isinstance(value, (dict, list)):
            return json.dumps(value)
        return str(value) if value is not None else ""
    return _TEMPLATE_RE.sub(_replace, template or "")


def _validate_new_node(node: dict) -> None:
    """Per-type config validation for Batch 3 node types."""
    ntype, config, nid = node["type"], node.get("config") or {}, node["id"]
    if ntype == "llm" and not config.get("prompt"):
        raise WorkflowError(f"node {nid}: llm needs config.prompt")
    if ntype == "agent" and not config.get("team"):
        raise WorkflowError(f"node {nid}: agent needs config.team (a team id)")
    if ntype == "tool" and (not isinstance(config.get("tool"), str) or config["tool"] not in TOOL_NODE_TOOLS):
        raise WorkflowError(f"node {nid}: tool must be one of {sorted(TOOL_NODE_TOOLS)}")
    if ntype == "code" and not config.get("expression"):
        raise WorkflowError(f"node {nid}: code needs config.expression")
    if ntype == "condition":
        if not isinstance(config.get("op"), str) or config["op"] not in CONDITION_OPS:
            raise WorkflowError(f"node {nid}: condition op must be one of {sorted(CONDITION_OPS)}")
        if "left" not in config or "right" not in config:
            raise WorkflowError(f"node {nid}: condition needs left and right")
    if ntype == "loop" and (not config.get("items") or not config.get("item_template")):
        raise WorkflowError(f"node {nid}: loop needs items and item_template")
    if ntype == "crawl":
        if not config.get("url"):
            raise WorkflowError(f"node {nid}: crawl needs config.url")
        try:
            max_pages = int(config.get("max_pages", 5))
            max_depth = int(config.get("max_depth", 1))
        except (TypeError, ValueError, OverflowError) as exc:
            raise WorkflowError(f"node {nid}: crawl limits must be integers") from exc
        if not 1 <= max_pages <= 20:
            raise WorkflowError(f"node {nid}: crawl max_pages must be 1..20")
        if not 0 <= max_depth <= 2:
            raise WorkflowError(f"node {nid}: crawl max_depth must be 0..2")
    if ntype == "extract" and not (config.get("pattern") or config.get("json_path")):
        raise WorkflowError(f"node {nid}: extract needs pattern or json_path")
    if ntype == "note" and not str(config.get("text") or "").strip():
        raise WorkflowError(f"node {nid}: note needs config.text (why this step exists)")
    if ntype == "human_input" and not config.get("prompt"):
        raise WorkflowError(f"node {nid}: human_input needs config.prompt")
    if ntype == "skill":
        # SG-0103: typed skill I/O. The skill itself is resolved at run
        # time (the registry may gain skills after the definition is
        # saved), so validation here covers only the node shape; an
        # unknown skill or a parameter-schema mismatch fails the node
        # at run time with a dead letter.
        if not isinstance(config.get("skill"), str) or not config["skill"].strip():
            raise WorkflowError(f"node {nid}: skill needs config.skill (a skill id)")
        if "params" in config and not isinstance(config["params"], dict):
            raise WorkflowError(f"node {nid}: skill config.params must be an object")
        output_type = config.get("output_type", "string")
        if output_type not in SKILL_OUTPUT_TYPES:
            raise WorkflowError(
                f"node {nid}: skill output_type must be one of {sorted(SKILL_OUTPUT_TYPES)}")


def _truthy(text: str) -> bool:
    return text.strip().lower() not in ("", "false", "0", "no", "none", "null")


# --- Cross-workspace run controls (D-WF-4, SG-0635) -----------------------
# In-process flags for running workflow runs, same pattern as media-job
# cancel (SG-0429): the control endpoint adds the id, the executor
# checks between nodes and clears the flag when it observes it. A flag
# that arrives after the run's last check lingers, but the run is
# terminal by then and a resume creates a NEW run row (new id), so a
# stale entry can never affect a later run.
_PAUSED_WORKFLOW_RUNS: set[str] = set()
_CANCELLED_WORKFLOW_RUNS: set[str] = set()


def request_workflow_run_pause(run_id: str) -> None:
    """Flag a running workflow run for cooperative pause (D-WF-4)."""
    _PAUSED_WORKFLOW_RUNS.add(run_id)


def request_workflow_run_cancel(run_id: str) -> None:
    """Flag a running/paused workflow run for cooperative stop (D-WF-4)."""
    _CANCELLED_WORKFLOW_RUNS.add(run_id)


def is_workflow_run_pause_requested(run_id: str) -> bool:
    return run_id in _PAUSED_WORKFLOW_RUNS


def is_workflow_run_cancel_requested(run_id: str) -> bool:
    return run_id in _CANCELLED_WORKFLOW_RUNS


def _clear_workflow_run_pause(run_id: str) -> None:
    _PAUSED_WORKFLOW_RUNS.discard(run_id)


def _clear_workflow_run_cancel(run_id: str) -> None:
    _CANCELLED_WORKFLOW_RUNS.discard(run_id)


def clear_workflow_run_controls(run_id: str) -> None:
    """Drop stale control flags for a run (used on resume/replay)."""
    _clear_workflow_run_pause(run_id)
    _clear_workflow_run_cancel(run_id)


def run_summary(definition: dict, node_results: dict) -> dict:
    """Final per-step summary (D-WF-8, SG-0645), derived — never stored.

    Counts every node in the definition: succeeded -> completed,
    failed, skipped (run_if false / after a failure), awaiting_input
    (blocked, with its node id + prompt), pending (not yet recorded —
    unexecuted, or the run was paused/cancelled mid-flight).
    """
    try:
        definition = _expanded(definition or {})
    except WorkflowError:
        definition = definition or {}
    node_ids = [n["id"] for n in (definition or {}).get("nodes") or []
                if isinstance(n, dict) and isinstance(n.get("id"), str)]
    counts = {"completed": 0, "failed": 0, "skipped": 0,
              "awaiting_input": 0, "pending": 0}
    blocked: dict | None = None
    for nid in node_ids:
        status = (node_results or {}).get(nid, {}).get("status")
        if status == "succeeded":
            counts["completed"] += 1
        elif status == "failed":
            counts["failed"] += 1
        elif status == "skipped":
            counts["skipped"] += 1
        elif status == "awaiting_input":
            counts["awaiting_input"] += 1
            blocked = {"node_id": nid,
                       "prompt": (node_results[nid] or {}).get("prompt", "")}
        else:
            counts["pending"] += 1
    return {"total": len(node_ids), **counts, "blocked": blocked}


# --- Restricted expression evaluator for the ``code`` node -----------------
# No imports, no attribute access, no function calls except a small safe
# set. This is deliberately NOT arbitrary code execution: a workflow run
# is non-interactive, so it must never run unchecked code. Full code
# execution stays in the Code Agent tab behind its approval gate.

import ast as _ast


# P4-B2 (P2-13): a workflow ``code`` node is the workflow author's own
# input, but an unbounded ``*`` is still a self-DoS: ``"x" * 10**9``
# allocates ~1 GB before anything notices. Repetition and
# concatenation results over this many characters/elements are
# refused instead of allocated. The bound is on the *result* size,
# checked from the operand lengths before allocating, so the check
# itself never allocates.
MAX_REPEAT_RESULT = 1_000_000


def _eval_expr(tree: _ast.AST, variables: dict) -> Any:
    if isinstance(tree, _ast.Expression):
        return _eval_expr(tree.body, variables)
    if isinstance(tree, _ast.Constant):
        return tree.value
    if isinstance(tree, _ast.Name):
        if tree.id in variables:
            return variables[tree.id]
        raise WorkflowError(f"code node: unknown name {tree.id!r}")
    if isinstance(tree, _ast.BinOp):
        left, right = _eval_expr(tree.left, variables), _eval_expr(tree.right, variables)
        if isinstance(tree.op, _ast.Add):
            if isinstance(left, (str, bytes, list, tuple)) and isinstance(right, type(left)):
                if len(left) + len(right) > MAX_REPEAT_RESULT:
                    raise WorkflowError(
                        "code node: concatenation result over "
                        f"{MAX_REPEAT_RESULT:,} characters/elements")
            return left + right
        if isinstance(tree.op, _ast.Sub):
            return left - right
        if isinstance(tree.op, _ast.Mult):
            seq, times = None, None
            if isinstance(left, (str, bytes, list, tuple)) and isinstance(right, int):
                seq, times = left, right
            elif isinstance(right, (str, bytes, list, tuple)) and isinstance(left, int):
                seq, times = right, left
            if seq is not None and times is not None and times > 0:
                if len(seq) * times > MAX_REPEAT_RESULT:
                    raise WorkflowError(
                        "code node: repetition result over "
                        f"{MAX_REPEAT_RESULT:,} characters/elements")
            return left * right
        if isinstance(tree.op, _ast.Div):
            return left / right
        if isinstance(tree.op, _ast.Mod):
            return left % right
        if isinstance(tree.op, _ast.FloorDiv):
            return left // right
        raise WorkflowError("code node: operator not allowed")
    if isinstance(tree, _ast.UnaryOp) and isinstance(tree.op, _ast.USub):
        return -_eval_expr(tree.operand, variables)
    if isinstance(tree, _ast.Compare) and len(tree.ops) == 1 and len(tree.comparators) == 1:
        left, right = _eval_expr(tree.left, variables), _eval_expr(tree.comparators[0], variables)
        op = tree.ops[0]
        if isinstance(op, _ast.Eq):
            return left == right
        if isinstance(op, _ast.NotEq):
            return left != right
        if isinstance(op, _ast.Gt):
            return left > right
        if isinstance(op, _ast.Lt):
            return left < right
        if isinstance(op, _ast.GtE):
            return left >= right
        if isinstance(op, _ast.LtE):
            return left <= right
        if isinstance(op, _ast.In):
            return left in right
        raise WorkflowError("code node: comparison not allowed")
    if isinstance(tree, _ast.BoolOp):
        values = [_eval_expr(v, variables) for v in tree.values]
        return all(values) if isinstance(tree.op, _ast.And) else any(values)
    if isinstance(tree, _ast.IfExp):
        return _eval_expr(tree.body, variables) if _eval_expr(tree.test, variables) else _eval_expr(tree.orelse, variables)
    if isinstance(tree, ( _ast.List, _ast.Tuple)):
        return [_eval_expr(e, variables) for e in tree.elts]
    if isinstance(tree, _ast.Dict):
        return {_eval_expr(k, variables): _eval_expr(v, variables)
                for k, v in zip(tree.keys, tree.values) if k is not None}
    if isinstance(tree, _ast.Subscript):
        return _eval_expr(tree.value, variables)[_eval_expr(tree.slice, variables)]
    if isinstance(tree, _ast.Call) and isinstance(tree.func, _ast.Name) and tree.func.id in SAFE_BUILTINS:
        return SAFE_BUILTINS[tree.func.id](*[_eval_expr(a, variables) for a in tree.args])
    raise WorkflowError("code node: expression form not allowed")


def eval_code_expression(expression: str, variables: dict) -> Any:
    """Evaluate a restricted expression. Raises WorkflowError on anything else."""
    try:
        tree = _ast.parse(expression, mode="eval")
    except SyntaxError as exc:
        raise WorkflowError(f"code node: invalid expression: {exc}") from exc
    return _eval_expr(tree, variables)


async def _run_node(
    node: dict, run_input: dict, node_outputs: dict, db: Any = None, user_id: str | None = None,
) -> Any:
    """Execute one node (no retries/timeout here — the caller wraps).

    ``db`` is required by the llm/agent/tool nodes (provider keys, team
    runs); it is threaded through from run_workflow_row. Direct
    execute_definition callers without a db get a clear error from
    those node types instead of a silent failure.
    """
    ntype = node["type"]
    config = node.get("config") or {}
    if ntype == "note":
        # Rationale node: output is its text (templatable downstream);
        # no model/tool call, so a run records why, not just what.
        return render_template(config.get("text", ""), run_input, node_outputs)
    if ntype == "text":
        return render_template(config.get("template", ""), run_input, node_outputs)
    if ntype == "transform":
        op = config.get("op")
        source = config.get("source")
        if source:
            text = str(_lookup(source, {"nodes": node_outputs, "input": run_input}) or "")
        elif node_outputs:
            text = str(list(node_outputs.values())[-1] or "")
        else:
            text = str(run_input.get("text", "") or "")
        if op == "upper":
            return text.upper()
        if op == "lower":
            return text.lower()
        if op == "reverse":
            return text[::-1]
        if op == "trim":
            return text.strip()
        if op == "title":
            return text.title()
        raise WorkflowError(f"unknown transform op: {op}")
    if ntype == "retrieve":

        from .rag import retrieve_hybrid_chunks
        from .rag_visibility import rag_visible_file_ids

        query = render_template(config.get("query", ""), run_input, node_outputs)
        file_ids = config.get("file_ids") or []
        if not file_ids:
            return []
        if db is None:
            raise WorkflowError("retrieve node needs a database session")
        # Stale-pointers decision (SG-0094/SG-0147, 2026-12-04): a
        # file id in a workflow definition that no longer exists is
        # left in the definition, not stripped on file delete —
        # rag_visible_file_ids selects by SQL existence, so dangling
        # ids silently drop out here and the run degrades to fewer
        # (or no) chunks instead of crashing or serving stale
        # content. Rewriting every definition on file delete would
        # mutate user-authored JSON for no user-visible gain.
        visible_ids = await rag_visible_file_ids(db, user_id, file_ids)
        chunks = retrieve_hybrid_chunks(query, visible_ids, top_k=int(config.get("top_k", 5))) if visible_ids else []
        return [c.get("citation", {}) for c in chunks]
    if ntype == "memory_save":
        from .memory import MemoryKind, save_memory

        content = render_template(config.get("content", ""), run_input, node_outputs)
        kind = config.get("kind", "semantic")
        if kind not in ("episodic", "semantic", "procedural"):
            raise WorkflowError(f"unknown memory kind: {kind}")
        record = await save_memory(content, kind=MemoryKind(kind), user_id=user_id or "")
        return {"memory_id": record.id if record else None}
    if ntype == "http_fetch":
        import httpx

        from .config import http_fetch_timeout
        from .ingest_url import html_to_text, validate_url

        url = render_template(config.get("url", ""), run_input, node_outputs).strip()
        validate_url(url)  # raises IngestUrlError (a ValueError) on rejection
        from .ingest_url import MAX_BODY_BYTES, BodyTooLarge, get_capped

        try:
            status, _headers, body = await get_capped(
                url, max_bytes=MAX_BODY_BYTES,
                headers={"User-Agent": "Sangam/1.0 (+local-first)"})
        except BodyTooLarge:
            raise WorkflowError("http_fetch page exceeds 2 MB limit") from None
        if status != 200:
            raise WorkflowError(f"http_fetch returned HTTP {status}")
        return html_to_text(body.decode("utf-8", errors="replace"))[:4000]
    if ntype == "llm":
        if db is None:
            raise WorkflowError("llm node needs a database session (provider keys)")
        from .llm import default_model_id, stream_completion

        prompt = render_template(config.get("prompt", ""), run_input, node_outputs)
        system = render_template(config.get("system", ""), run_input, node_outputs)
        model = config.get("model") or await default_model_id(db, user_id=user_id)
        if not model:
            raise WorkflowError("llm node: no model configured")
        messages = ([{"role": "system", "content": system}] if system else []) + [{"role": "user", "content": prompt}]
        parts: list[str] = []
        async for chunk in stream_completion(model, messages, db,
                                             temperature=float(config.get("temperature", 0.7)),
                                             user_id=user_id):
            parts.append(chunk if isinstance(chunk, str) else (getattr(chunk, "text", None) or ""))
        return "".join(parts)
    if ntype == "agent":
        if db is None:
            raise WorkflowError("agent node needs a database session")
        from .llm import default_model_id
        from .teams.runner import run_team

        task = render_template(config.get("task", ""), run_input, node_outputs)
        model = config.get("model") or await default_model_id(db, user_id=user_id)
        result = await run_team(config["team"], task, model, db, user_id=user_id)
        return {"team": config["team"], "output": result.output if hasattr(result, "output") else str(result)}
    if ntype == "tool":
        from .tools.builtin import code_map_handler, web_search_handler

        args = {}
        for key, value in (config.get("args") or {}).items():
            args[key] = render_template(str(value), run_input, node_outputs) if isinstance(value, str) else value
        if config["tool"] == "web_search":
            return await web_search_handler(args.get("query", ""), int(args.get("max_results", 5) or 5))
        return await code_map_handler(args.get("query", ""), args.get("target", ""))
    if ntype == "code":
        expression = render_template(config.get("expression", ""), run_input, node_outputs)
        variables = {"input": run_input, "nodes": node_outputs}
        for key, value in (config.get("variables") or {}).items():
            rendered = render_template(str(value), run_input, node_outputs) if isinstance(value, str) else value
            try:
                variables[key] = json.loads(rendered) if isinstance(rendered, str) and rendered[:1] in "[{" else rendered
            except (ValueError, TypeError):
                variables[key] = rendered
        return eval_code_expression(expression, variables)
    if ntype == "condition":
        left = render_template(str(config["left"]), run_input, node_outputs)
        right = render_template(str(config["right"]), run_input, node_outputs)
        op = config["op"]
        try:
            left_v: Any = json.loads(left)
        except (ValueError, TypeError):
            left_v = left
        try:
            right_v: Any = json.loads(right)
        except (ValueError, TypeError):
            right_v = right
        if op == "==":
            value = left_v == right_v
        elif op == "!=":
            value = left_v != right_v
        elif op == "contains":
            value = str(right) in str(left)
        else:
            try:
                value = {"<": left_v < right_v, ">": left_v > right_v,
                         "<=": left_v <= right_v, ">=": left_v >= right_v}[op]
            except TypeError as exc:
                raise WorkflowError(f"condition: cannot compare: {exc}") from exc
        return {"branch": "true" if value else "false", "value": value}
    if ntype == "loop":
        raw_items = render_template(config.get("items", ""), run_input, node_outputs)
        try:
            items = json.loads(raw_items)
        except (ValueError, TypeError):
            items = [p.strip() for p in raw_items.split(",") if p.strip()]
        if not isinstance(items, list):
            items = [items]
        out = []
        for i, item in enumerate(items):
            out.append(render_template(config["item_template"], run_input, node_outputs,
                                       extra={"item": item, "item_index": i}))
            if i % 1000 == 999:
                # D-OPT6-9: yield to the event loop so control endpoints
                # (pause/cancel) and other requests stay responsive
                # during a long loop. Without this a CPU-bound loop
                # (200k items ≈ 1.5 s) starved the loop and pause
                # requests could only be processed after the run had
                # effectively finished — the pause lost the race.
                await asyncio.sleep(0)
        return out
    if ntype == "crawl":
        import httpx
        from urllib.parse import urljoin, urlparse

        from .config import http_fetch_timeout
        from .ingest_url import html_to_text, validate_url
        from html.parser import HTMLParser

        class _Links(HTMLParser):
            def __init__(self) -> None:
                super().__init__()
                self.links: list[str] = []
                self.title = ""

            def handle_starttag(self, tag: str, attrs: list) -> None:
                if tag == "a":
                    href = dict(attrs).get("href")
                    if href:
                        self.links.append(href)

        start = render_template(config["url"], run_input, node_outputs).strip()
        max_pages = int(config.get("max_pages", 5))
        max_depth = int(config.get("max_depth", 1))
        host = urlparse(start).netloc
        seen: set[str] = set()
        queue: list[tuple[str, int]] = [(start, 0)]
        pages: list[dict] = []
        async with async_client(timeout=http_fetch_timeout(), follow_redirects=False) as client:
            while queue and len(pages) < max_pages:
                url, depth = queue.pop(0)
                if url in seen:
                    continue
                seen.add(url)
                try:
                    validate_url(url)
                    from .ingest_url import MAX_BODY_BYTES, read_capped

                    async with client.stream(
                            "GET", url,
                            headers={"User-Agent": "Sangam/1.0 (+local-first)"}) as resp:
                        if resp.status_code != 200:
                            continue
                        html = (await read_capped(resp, MAX_BODY_BYTES)).decode(
                            "utf-8", errors="replace")
                except Exception:
                    continue
                parser = _Links()
                parser.feed(html)
                pages.append({"url": url, "text": html_to_text(html)[:2000],
                              "links": [l for l in parser.links if l.startswith("http")][:50]})
                if depth < max_depth:
                    for link in parser.links:
                        absolute = urljoin(url, link)
                        if urlparse(absolute).netloc == host and absolute not in seen:
                            queue.append((absolute, depth + 1))
        return pages
    if ntype == "extract":
        source = config.get("source")
        if source:
            text = str(_lookup(source, {"nodes": node_outputs, "input": run_input}) or "")
        elif node_outputs:
            text = str(list(node_outputs.values())[-1] or "")
        else:
            text = str(run_input.get("text", "") or "")
        if config.get("pattern"):
            matches = [m.groupdict() for m in re.finditer(config["pattern"], text)]
            return matches if config.get("mode", "all") == "all" else (matches[0] if matches else {})
        path = config["json_path"]
        try:
            data = json.loads(text)
        except (ValueError, TypeError) as exc:
            raise WorkflowError(f"extract: source is not JSON: {exc}") from exc
        return _lookup(path, data if isinstance(data, dict) else {"value": data})
    if ntype == "prompt_transform":
        out = {}
        for key in ("system", "user"):
            if config.get(key):
                out[key] = render_template(config[key], run_input, node_outputs)
        if not out and config.get("template"):
            return render_template(config["template"], run_input, node_outputs)
        return out
    if ntype == "human_input":
        # Submitted values arrive under run_input["human_input"][node_id].
        # Without one, pause the run (HumanInputNeeded) — never invent
        # an approval or a form answer.
        submitted = run_input.get("human_input") or {}
        if isinstance(submitted, dict) and node["id"] in submitted:
            return submitted[node["id"]]
        raise HumanInputNeeded(node["id"], config.get("prompt", ""))
    if ntype == "skill":
        # SG-0103: typed skill I/O. Params render as templates (like
        # every other node), then the executor validates them against
        # the skill's declared parameter schema — a mismatch fails the
        # node. The string result is coerced to config.output_type.
        from .skills.router import get_router

        params: dict[str, Any] = {}
        for key, value in (config.get("params") or {}).items():
            params[key] = (render_template(str(value), run_input, node_outputs)
                           if isinstance(value, str) else value)
        result = await get_router().execute(config["skill"], params)
        if result.error:
            raise WorkflowError(f"skill node {node['id']}: {result.error}")
        if result.result is None:
            raise WorkflowError(f"skill node {node['id']}: skill returned no result")
        return _coerce_skill_output(
            node["id"], result.result, config.get("output_type", "string"))
    raise WorkflowError(f"unknown node type: {ntype}")



def node_fingerprint(node: dict) -> str:
    """Stable hash of a node's executable identity (P3-76, D-P3-76-3):
    type + config + run_if. Partial re-execution compares these."""
    material = json.dumps(
        {"type": node.get("type"), "config": node.get("config") or {},
         "run_if": node.get("run_if")},
        sort_keys=True, default=str)
    return hashlib.sha256(material.encode("utf-8")).hexdigest()[:16]


def plan_partial_rerun(definition: dict, old_results: dict) -> dict:
    """Which nodes re-run vs reuse (P3-76 partial re-execution).

    A node re-runs when it is new, its fingerprint changed since the
    old run, it did not succeed before, or any upstream dependency
    re-runs (edges + ``{{nodes.x}}`` template refs). Succeeded,
    unchanged, unaffected nodes are reused from the checkpoint.
    Pre-batch runs carry no fingerprints: nothing is provably
    unchanged, so everything re-runs and ``fingerprints_missing``
    says why.
    """
    definition = _expanded(definition)
    order = validate_definition(definition)
    by_id = {n["id"]: n for n in definition["nodes"]}
    old_results = old_results or {}
    fingerprints_missing = any(
        isinstance(old_results.get(nid), dict)
        and old_results[nid].get("status") == "succeeded"
        and not old_results[nid].get("fingerprint")
        for nid in order)
    # upstream[nid] = nodes nid depends on
    upstream: dict[str, set[str]] = {nid: set() for nid in order}
    for edge in definition.get("edges") or []:
        if isinstance(edge, dict) and edge.get("from") in upstream and edge.get("to") in upstream:
            upstream[edge["to"]].add(edge["from"])
    for nid, node in by_id.items():
        text = str(node.get("config") or {}) + str(node.get("run_if") or "")
        for ref in re.findall(r"nodes\.([A-Za-z0-9_-]+)", text):
            if ref in upstream and ref != nid:
                upstream[nid].add(ref)
    rerun: list[str] = []
    reuse: list[str] = []
    rerun_set: set[str] = set()
    for nid in order:
        old = old_results.get(nid) or {}
        changed = (
            old.get("status") != "succeeded"
            or not old.get("fingerprint")
            or old.get("fingerprint") != node_fingerprint(by_id[nid])
            or bool(upstream[nid] & rerun_set))
        if changed:
            rerun.append(nid)
            rerun_set.add(nid)
        else:
            reuse.append(nid)
    return {"rerun": rerun, "reuse": reuse,
            "fingerprints_missing": fingerprints_missing}


def app_form_schema(definition: dict, workflow_name: str = "") -> dict:
    """App Mode form (P3-76): named inputs only.

    Declared ``definition.app.inputs`` wins; otherwise inputs are
    derived from ``{{input.x}}`` template references in node configs.
    """
    definition = _expanded(definition)
    app = definition.get("app") if isinstance(definition.get("app"), dict) else {}
    declared = app.get("inputs") if isinstance(app.get("inputs"), list) else None
    inputs: list[dict] = []
    if declared:
        for item in declared:
            if isinstance(item, dict) and item.get("name"):
                inputs.append({
                    "name": str(item["name"]),
                    "label": str(item.get("label") or item["name"]),
                    "type": str(item.get("type") or "text"),
                    "required": bool(item.get("required", True)),
                    "default": item.get("default"),
                    "options": item.get("options") if isinstance(item.get("options"), list) else None,
                    "help": str(item.get("help") or ""),
                })
    else:
        names: list[str] = []
        for node in definition.get("nodes") or []:
            text = str(node.get("config") or {}) + str(node.get("run_if") or "")
            for name in re.findall(r"input\.([A-Za-z0-9_-]+)", text):
                if name not in names:
                    names.append(name)
        inputs = [{"name": n, "label": n.replace("_", " ").title(),
                   "type": "text", "required": True, "default": None}
                  for n in names]
    return {"title": str(app.get("title") or workflow_name or "Workflow app"),
            "description": str(app.get("description") or ""),
            "inputs": inputs}

async def execute_definition(
    definition: dict,
    run_input: dict,
    *,
    on_node_done=None,
    db: Any = None,
    user_id: str | None = None,
    resume_outputs: dict | None = None,
    resume_results: dict | None = None,
    should_stop=None,
) -> tuple[dict, dict, str | None]:
    """Execute a validated definition.

    Returns (node_outputs, node_results, error). Validation errors
    raise WorkflowError before anything runs; a node failure does
    NOT raise — it returns the error, with node_results recording
    every node's status (failed node + skipped rest = dead letter).

    ``on_node_done`` is called after every node (and awaited when it
    returns an awaitable) so the caller can persist a live checkpoint
    (D-WF-3). ``resume_outputs``/``resume_results`` carry the
    checkpoint of a paused/failed/interrupted run: nodes recorded as
    ``succeeded`` there are reused without re-executing (D-WF-4);
    every other node is (re-)evaluated, so a failed node re-runs and
    ``run_if`` gates are re-checked against the (possibly patched)
    input. ``should_stop`` is called before each node and returns
    "pause" | "cancel" | None; a stop takes effect at the next node
    boundary, marks the remaining nodes ``pending`` (not skipped —
    they have not run yet and may run on resume), and returns
    ``paused:<node_id>`` / ``cancelled:<node_id>`` as the error.
    """
    import inspect as _inspect

    async def _notify(nid: str, result: dict) -> None:
        if not on_node_done:
            return
        outcome = on_node_done(nid, result)
        if _inspect.isawaitable(outcome):
            await outcome

    definition = _expanded(definition)
    order = validate_definition(definition)
    by_id = {n["id"]: n for n in definition["nodes"]}
    node_outputs: dict[str, Any] = dict(resume_outputs or {})
    node_results: dict[str, dict] = {}
    failed = False
    failure_error: str | None = None
    awaiting_node: str | None = None
    stopped: str | None = None
    stop_node: str | None = None
    for nid in order:
        if resume_results and resume_results.get(nid, {}).get("status") == "succeeded":
            # Checkpoint reuse (D-WF-4): never re-execute a node that
            # already succeeded — non-idempotent nodes (llm, agent)
            # must not run twice for one logical run.
            node_results[nid] = dict(resume_results[nid])
            node_outputs[nid] = (resume_outputs or {}).get(nid)
            await _notify(nid, node_results[nid])
            continue
        if stopped is not None:
            node_results[nid] = {"status": "pending", "output": None, "error": None,
                                 "attempts": 0, "reason": f"{stopped} at {stop_node}"}
            continue
        if awaiting_node is not None:
            node_results[nid] = {"status": "skipped", "output": None, "error": None,
                                 "attempts": 0, "reason": f"awaiting_input at {awaiting_node}"}
            continue
        if failed:
            node_results[nid] = {"status": "skipped", "output": None, "error": None, "attempts": 0}
            continue
        if should_stop is not None:
            action = should_stop()
            if action in ("pause", "cancel"):
                stopped = action
                stop_node = nid
                failure_error = f"{'paused' if action == 'pause' else 'cancelled'}:{nid}"
                node_results[nid] = {"status": "pending", "output": None, "error": None,
                                     "attempts": 0, "reason": f"{action} at {nid}"}
                await _notify(nid, node_results[nid])
                continue
        node = by_id[nid]
        # Batch 3: run_if gates a node on a rendered condition (e.g. the
        # output of a condition node: {{nodes.check.branch}} == 'true' is
        # expressed as run_if "{{nodes.check.branch}}" — truthy runs).
        if node.get("run_if") is not None:
            rendered = render_template(str(node["run_if"]), run_input, node_outputs)
            if not _truthy(rendered):
                node_results[nid] = {"status": "skipped", "output": None,
                                     "error": None, "attempts": 0, "reason": "run_if false"}
                await _notify(nid, node_results[nid])
                continue
        retries = node.get("retries", 0)
        timeout = node.get("timeout_seconds", DEFAULT_TIMEOUT_SECONDS)
        attempts = 0
        last_error: Exception | None = None
        output: Any = None
        for attempt in range(retries + 1):
            attempts = attempt + 1
            try:
                output = await asyncio.wait_for(
                    _run_node(node, run_input, node_outputs, db=db, user_id=user_id), timeout=timeout
                )
                last_error = None
                break
            except HumanInputNeeded as exc:
                # A pause is not a failure and is never retried: record
                # it and stop the run here; resume replays from input.
                node_results[nid] = {"status": "awaiting_input", "output": None,
                                     "error": None, "attempts": attempts,
                                     "prompt": exc.prompt}
                awaiting_node = nid
                failure_error = f"awaiting_input:{nid}"
                break
            except Exception as exc:  # noqa: BLE001 — recorded, then retried/failed
                last_error = exc
                if attempt < retries:
                    await asyncio.sleep(0.05 * (attempt + 1))
        if awaiting_node is not None:
            await _notify(nid, node_results[nid])
            continue
        if last_error is not None:
            node_results[nid] = {
                "status": "failed", "output": None,
                "error": str(last_error)[:500], "attempts": attempts,
            }
            failed = True
            failure_error = str(last_error)[:500]
        else:
            node_outputs[nid] = output
            node_results[nid] = {"status": "succeeded", "output": output, "error": None,
                                 "attempts": attempts,
                                 "fingerprint": node_fingerprint(node)}
        await _notify(nid, node_results[nid])
    return node_outputs, node_results, failure_error


async def playground_step(definition: dict, run_input: dict,
                          outputs: dict | None = None,
                          results: dict | None = None,
                          *, steps: int = 1, db: Any = None,
                          user_id: str | None = None) -> dict:
    """Playground step control (P7-15): advance a graph by ``steps``
    nodes from a client-held checkpoint, persisting nothing.

    Succeeded nodes in ``results`` are reused (never re-executed, the
    same checkpoint rule as resume); the next ``steps`` nodes in
    topological order run for real through the engine — same
    validation, timeouts, retries and dead letters as a saved run.
    Returns the new checkpoint plus ``done`` / ``next_node`` so the
    canvas can colour nodes and offer Step / Run-to-end / Reset.
    """
    if not isinstance(steps, int) or not 1 <= steps <= 50:
        raise WorkflowError("steps must be 1..50")
    expanded = _expanded(definition)
    order = validate_definition(expanded)
    seen = {"count": 0}

    def should_stop() -> str | None:
        seen["count"] += 1
        return "pause" if seen["count"] > steps else None

    new_outputs, new_results, error = await execute_definition(
        expanded, run_input or {}, db=db, user_id=user_id,
        resume_outputs=outputs or {}, resume_results=results or {},
        should_stop=should_stop)
    # A pause at the step boundary is the control working, not an error.
    if error and error.startswith("paused:"):
        error = None
    pending = [nid for nid in order
               if new_results.get(nid, {}).get("status") in (None, "pending")]
    return {"outputs": new_outputs, "node_results": new_results,
            "error": error, "order": order,
            "done": not pending and not error,
            "next_node": pending[0] if pending else None}


async def _record_workflow_event(db: Any, run: Any, event: str, detail: str = "") -> None:
    """Append one audit-trail row (D-WF-6, SG-0640). No commit here —
    the caller commits, so the event lands atomically with the run
    state it describes."""
    from .models import WorkflowRunEvent

    db.add(WorkflowRunEvent(
        id=f"wfe-{uuid.uuid4().hex[:12]}",
        run_id=run.id, workflow_id=run.workflow_id, user_id=run.user_id,
        event=event, detail=(detail or "")[:2000],
    ))


def _finalize_run(run: Any, outputs: dict, results: dict, error: str | None) -> None:
    """Write the terminal (or paused) state onto a run row.

    ``awaiting_input`` / ``paused`` stay open (``finished_at`` None)
    so the run can resume from its checkpoint; ``cancelled`` is
    terminal but keeps completed outputs; anything else is
    succeeded/failed with ``finished_at`` set.
    """
    run.output_json = _json.dumps(outputs)
    run.node_results_json = _json.dumps(results)
    if error and error.startswith("awaiting_input:"):
        run.error = None
        run.status = "awaiting_input"
        run.finished_at = None
    elif error and error.startswith("paused:"):
        run.error = None
        run.status = "paused"
        run.finished_at = None
    elif error and error.startswith("cancelled:"):
        run.error = None
        run.status = "cancelled"
        run.finished_at = datetime.now(UTC)
    else:
        run.error = error
        run.status = "failed" if error else "succeeded"
        run.finished_at = datetime.now(UTC)


async def run_workflow_row(wf: Any, db: Any, run_input: dict,
                           *, idempotency_key: str | None = None,
                           replay_of: str | None = None,
                           on_node_done=None, should_stop=None) -> Any:
    """Persist + execute one workflow run (used by routes and scheduler).

    Idempotency: if ``idempotency_key`` matches a finished run of the
    same workflow, that run is returned without re-executing.

    Synchronous execution: the caller awaits the whole run. Manual
    runs, replays and resumes use the background executor instead
    (D-WF-2); this stays the path for webhooks and the scheduler.
    """
    from sqlalchemy import select

    from .models import WorkflowRun

    if idempotency_key:
        existing = (await db.execute(
            select(WorkflowRun).where(
                WorkflowRun.workflow_id == wf.id,
                WorkflowRun.idempotency_key == idempotency_key,
                WorkflowRun.status.in_(["succeeded", "failed"]),
            )
        )).scalars().first()
        if existing:
            return existing
    # D-STAB6-3: a corrupt stored definition cannot run — raise the
    # WorkflowError callers already turn into a failed run.
    definition = loads_or(wf.definition_json, None)
    if not isinstance(definition, dict):
        raise WorkflowError(
            f"Workflow {wf.id}: stored definition is corrupt and cannot run")
    run = WorkflowRun(
        id=f"wfr-{uuid.uuid4().hex[:12]}",
        workflow_id=wf.id,
        user_id=wf.user_id,
        status="running",
        input_json=_json.dumps(run_input),
        idempotency_key=idempotency_key,
        replay_of=replay_of,
        started_at=datetime.now(UTC),
    )
    db.add(run)
    await db.flush()
    await _record_workflow_event(db, run, "run.started",
                                 f"Workflow {wf.name} started"
                                 + (f" (replay of {replay_of})" if replay_of else ""))
    try:
        outputs, results, error = await execute_definition(
            definition, run_input, db=db, user_id=wf.user_id,
            on_node_done=on_node_done, should_stop=should_stop)
    except WorkflowError as exc:
        outputs, results, error = {}, {}, str(exc)
    _finalize_run(run, outputs, results, error)
    await _record_workflow_event(
        db, run,
        {"awaiting_input": "run.awaiting_input", "paused": "run.paused",
         "cancelled": "run.cancelled", "failed": "run.failed",
         "succeeded": "run.succeeded"}[run.status],
        run.error or "")
    # SG-0647 (D-SN-9b): the completion/attention notification records
    # in the same commit as the run's terminal state, so the two can
    # never split — even when the run failed.
    from .notifications import record_workflow_run_notification

    await record_workflow_run_notification(db, run, wf.name)
    await db.commit()
    await db.refresh(run)
    return run


async def create_resumed_run_row(wf: Any, db: Any, old_run: Any, *,
                                 human_input: dict | None = None,
                                 input_patch: dict | None = None) -> Any:
    """Create the run row for a resume (D-WF-4, SG-0635/0643).

    Creates a NEW run row linked via ``replay_of`` (the old row stays
    as the checkpoint record) with the merged input (original input +
    submitted ``human_input`` values + ``input_patch`` for a redirect)
    and the checkpoint's succeeded nodes copied into its
    ``node_results_json``/``output_json``. Execution is NOT done here:
    the caller queues ``execute_workflow_run_background``, which
    reuses those nodes without re-executing them. Raises WorkflowError
    when the old run is not resumable.
    """
    if old_run.status not in ("paused", "awaiting_input", "failed", "interrupted"):
        raise WorkflowError(f"run is {old_run.status}, not resumable")
    from .models import WorkflowRun

    # D-STAB6-3: corrupt old input/results degrade to {} — the resume
    # replays with no checkpoint reuse; nodes re-execute.
    merged = loads_or(old_run.input_json, {})
    if human_input:
        merged_human = dict(merged.get("human_input") or {})
        merged_human.update(human_input)
        merged["human_input"] = merged_human
    if input_patch:
        merged.update(input_patch)
    old_results = loads_or(old_run.node_results_json, {})
    old_outputs = loads_or(old_run.output_json, {})
    # Only succeeded nodes are reused; failed / skipped / pending /
    # awaiting nodes are (re-)evaluated against the merged input.
    resume_results = {nid: r for nid, r in old_results.items()
                      if isinstance(r, dict) and r.get("status") == "succeeded"}
    resume_outputs = {nid: old_outputs[nid] for nid in resume_results if nid in old_outputs}
    run = WorkflowRun(
        id=f"wfr-{uuid.uuid4().hex[:12]}",
        workflow_id=wf.id,
        user_id=wf.user_id,
        status="running",
        input_json=_json.dumps(merged),
        output_json=_json.dumps(resume_outputs),
        node_results_json=_json.dumps(resume_results),
        replay_of=old_run.id,
        started_at=datetime.now(UTC),
    )
    db.add(run)
    await db.flush()
    await _record_workflow_event(
        db, run, "run.resumed",
        f"Resumed from {old_run.id} ({old_run.status}); "
        f"{len(resume_results)} node(s) reused from checkpoint"
        + ("; input redirected" if input_patch else ""))
    clear_workflow_run_controls(old_run.id)
    await db.commit()
    await db.refresh(run)
    return run


async def execute_workflow_run_background(run_id: str, user_id: str) -> None:
    """Background executor (D-WF-2, SG-0637): runs a pre-created run
    row on its own session, persisting the checkpoint after every
    node (D-WF-3) and honouring pause/cancel flags between nodes
    (D-WF-4). Never raises: a failure to load the run is a no-op,
    and an executor crash is recorded on the run row as a failure.
    """

    from .database import AsyncSessionLocal
    from .models import Workflow, WorkflowRun

    try:
        async with AsyncSessionLocal() as db:
            run = await db.get(WorkflowRun, run_id)
            if run is None or run.user_id != user_id or run.status != "running":
                return
            wf = await db.get(Workflow, run.workflow_id)
            if wf is None:
                return
            definition = _json.loads(wf.definition_json or "{}")
            run_input = _json.loads(run.input_json or "{}")
            # Resume-from-checkpoint runs carry their checkpoint in the
            # new row's node_results/output (written by the route when
            # it creates the resumed run); ordinary runs start empty.
            resume_results = _json.loads(run.node_results_json or "{}")
            resume_outputs = _json.loads(run.output_json or "{}")
            checkpoint_results: dict = dict(resume_results)
            checkpoint_outputs: dict = dict(resume_outputs)
            await _record_workflow_event(db, run, "run.started",
                                         f"Workflow {wf.name} started in background"
                                         + (f" (replay of {run.replay_of})" if run.replay_of else "")
                                         + (f"; {len(resume_results)} node(s) reused from checkpoint"
                                            if resume_results else ""))
            await db.commit()

            async def _persist(nid: str, result: dict) -> None:
                checkpoint_results[nid] = result
                if result.get("status") == "succeeded":
                    checkpoint_outputs[nid] = result.get("output")
                run.node_results_json = _json.dumps(checkpoint_results)
                run.output_json = _json.dumps(checkpoint_outputs)
                await db.commit()

            def _should_stop() -> str | None:
                if is_workflow_run_cancel_requested(run_id):
                    _clear_workflow_run_cancel(run_id)
                    return "cancel"
                if is_workflow_run_pause_requested(run_id):
                    _clear_workflow_run_pause(run_id)
                    return "pause"
                return None

            try:
                outputs, results, error = await execute_definition(
                    definition, run_input, db=db, user_id=wf.user_id,
                    on_node_done=_persist, should_stop=_should_stop,
                    resume_outputs=resume_outputs or None,
                    resume_results=resume_results or None)
            except WorkflowError as exc:
                outputs, results, error = {}, {}, str(exc)
            except Exception as exc:  # noqa: BLE001 — executor crash is a run failure, never a lost run
                outputs, results, error = checkpoint_outputs, checkpoint_results, str(exc)[:500]
            _finalize_run(run, outputs, results, error)
            await _record_workflow_event(
                db, run,
                {"awaiting_input": "run.awaiting_input", "paused": "run.paused",
                 "cancelled": "run.cancelled", "failed": "run.failed",
                 "succeeded": "run.succeeded"}[run.status],
                run.error or "")
            # SG-0647 (D-SN-9c): same notification as run_workflow_row,
            # for manual/replay/resume runs (the background path).
            from .notifications import record_workflow_run_notification

            await record_workflow_run_notification(db, run, wf.name)
            await db.commit()
    except Exception:
        # The executor must never crash the process or the response
        # that queued it; the run row keeps its last checkpoint and
        # startup reconciliation (D-WF-5) will mark it interrupted.
        pass


async def reconcile_interrupted_workflow_runs() -> int:
    """Startup reconciliation (D-WF-5, SG-0636): runs left ``running``
    when the process died can never still be executing, so mark them
    ``interrupted`` with a resumable checkpoint instead of letting a
    stale ``running`` row lie forever. ``paused`` / ``awaiting_input``
    runs are untouched — their checkpoints are durable. Returns the
    count reconciled. Best-effort: never raises.
    """
    try:
        from sqlalchemy import select

        from .database import AsyncSessionLocal
        from .models import Workflow, WorkflowRun

        async with AsyncSessionLocal() as db:
            rows = (await db.execute(
                select(WorkflowRun).where(WorkflowRun.status == "running")
            )).scalars().all()
            for run in rows:
                run.status = "interrupted"
                run.error = ("Run was interrupted by an application restart; "
                             "resume from its checkpoint to continue.")
                run.finished_at = datetime.now(UTC)
                await _record_workflow_event(
                    db, run, "run.interrupted",
                    "Marked interrupted on startup; checkpoint preserved for resume.")
                # SG-0647 (D-SN-9e): a worker restart is an attention
                # event — the interrupted run gets its notification in
                # the same commit that marks it interrupted, so a
                # restart can never lose the notification. The marking
                # itself never depends on the recording: a recording
                # failure is logged and the run is still marked, and
                # the reconciliation endpoint backfills it later
                # (D-SN-10).
                try:
                    from .notifications import record_workflow_run_notification

                    wf = await db.get(Workflow, run.workflow_id)
                    await record_workflow_run_notification(
                        db, run, wf.name if wf is not None else run.workflow_id)
                except Exception as exc:  # noqa: BLE001 — marking must proceed
                    import logging as _logging

                    _logging.getLogger(__name__).warning(
                        "interrupted-run notification failed for %s: %s", run.id, exc)
            await db.commit()
            return len(rows)
    except Exception:
        return 0


async def start_workflow_scheduler(app=None) -> None:
    """Opt-in scheduler loop (SANGAM_WORKFLOW_SCHEDULER=1).

    Every 30s, runs enabled workflows whose trigger is not manual and
    whose next_run has passed, then recomputes next_run. Kept out of
    the default path so tests and smoke runs never get surprise runs.
    """
    if os.environ.get("SANGAM_WORKFLOW_SCHEDULER") != "1":
        return
    from sqlalchemy import select

    from .automations import parse_schedule
    from .models import Workflow

    while True:
        await asyncio.sleep(30)
        try:
            from .database import AsyncSessionLocal

            async with AsyncSessionLocal() as db:
                now = datetime.now(UTC)
                rows = (await db.execute(
                    select(Workflow).where(
                        Workflow.enabled.is_(True),
                        Workflow.trigger != "manual",
                        Workflow.next_run.is_not(None),
                        Workflow.next_run <= now,
                    )
                )).scalars().all()
                for wf in rows:
                    due_at = wf.next_run
                    try:
                        await run_workflow_row(wf, db, {})
                    except Exception as exc:
                        # SG-0647 (D-SN-9d): a scheduler execution that
                        # raises is still recorded. ``run_workflow_row``
                        # creates the run row FIRST, so a raise after
                        # that leaves a stuck "running" run row in this
                        # session — the query below flushes it into
                        # view, and the run-keyed attention notification
                        # records it (the iteration-end commit persists
                        # both). Only when no run row exists at all
                        # (the raise happened before creation) is the
                        # slot-keyed failure notification used, so a
                        # re-tick of the same due slot dedups. Best
                        # effort: a broken session fails the recording
                        # and the iteration-end commit, and the next
                        # tick retries the still-due workflow.
                        try:
                            from .models import WorkflowRun as _WFR

                            from .notifications import (
                                dedup_key_for_workflow_slot,
                                record_notification,
                                record_workflow_run_notification,
                            )

                            stuck = (await db.execute(
                                select(_WFR).where(
                                    _WFR.workflow_id == wf.id,
                                    _WFR.status == "running",
                                ).order_by(_WFR.started_at.desc())
                            )).scalars().first()
                            if stuck is not None:
                                # The raise left a "running" run row: it
                                # genuinely failed, so finalize it as
                                # failed (with its event) instead of
                                # leaving a stale "running" row — the
                                # notification then records the failure.
                                stuck.status = "failed"
                                stuck.error = str(exc)[:500]
                                stuck.finished_at = datetime.now(UTC)
                                await _record_workflow_event(
                                    db, stuck, "run.failed", stuck.error)
                                await record_workflow_run_notification(db, stuck, wf.name)
                            else:
                                await record_notification(
                                    db, user_id=wf.user_id,
                                    dedup_key=dedup_key_for_workflow_slot(wf.id, due_at),
                                    kind="workflow_failed",
                                    title=f"Workflow {wf.name} failed",
                                    body=(f"The scheduled workflow run failed before "
                                          f"starting: {str(exc)[:500]}"),
                                    source_type="workflow", source_id=wf.id)
                        except Exception:  # noqa: BLE001 — the loop never dies
                            pass
                    wf.next_run = parse_schedule(wf.trigger)
                    await db.commit()
        except Exception:
            pass


# --- P8-LIFE-1 workflow depth: refs check, diff, bundle, versions ---

def check_template_refs(definition: dict) -> list[str]:
    """Warnings for {{nodes.<id>}} refs that cannot resolve.

    A typo previously rendered as "" silently. Input keys are only
    known at run time, so only node refs are checked: unknown node,
    self-reference, or a node that is not upstream of the referrer.
    """
    try:
        expanded = _expanded(definition)
        order = validate_definition(expanded)
    except WorkflowError:
        return []
    nodes = expanded.get("nodes") or []
    ids = {n["id"] for n in nodes if isinstance(n, dict)}
    position = {nid: i for i, nid in enumerate(order)}
    warnings: list[str] = []
    for node in nodes:
        if not isinstance(node, dict):
            continue
        blob = json.dumps(node.get("config") or {})
        for ref in sorted(set(_TEMPLATE_RE.findall(blob))):
            if not ref.startswith("nodes."):
                continue
            target = ref.split(".")[1] if len(ref.split(".")) > 1 else ""
            if target not in ids:
                warnings.append(
                    f"node {node['id']}: {{{{{ref}}}}} names no node in this workflow")
            elif target == node["id"]:
                warnings.append(f"node {node['id']}: {{{{{ref}}}}} refers to itself")
            elif position.get(target, 0) > position.get(node["id"], 0):
                warnings.append(
                    f"node {node['id']}: {{{{{ref}}}}} runs after it, so it will be empty")
    return warnings


def definition_diff(old: dict, new: dict) -> dict:
    """Deterministic node/edge diff between two definitions."""
    def nodes_of(d):
        return {n["id"]: n for n in (d or {}).get("nodes") or []
                if isinstance(n, dict) and n.get("id")}
    def edges_of(d):
        return {(e.get("from"), e.get("to")) for e in (d or {}).get("edges") or []
                if isinstance(e, dict)}
    old_n, new_n = nodes_of(old), nodes_of(new)
    changed = []
    for nid in sorted(old_n.keys() & new_n.keys()):
        if json.dumps(old_n[nid], sort_keys=True) != json.dumps(new_n[nid], sort_keys=True):
            fields = sorted(k for k in set(old_n[nid]) | set(new_n[nid])
                            if old_n[nid].get(k) != new_n[nid].get(k))
            changed.append({"id": nid, "fields": fields})
    return {
        "added_nodes": sorted(new_n.keys() - old_n.keys()),
        "removed_nodes": sorted(old_n.keys() - new_n.keys()),
        "changed_nodes": changed,
        "added_edges": [list(e) for e in sorted(edges_of(new) - edges_of(old))],
        "removed_edges": [list(e) for e in sorted(edges_of(old) - edges_of(new))],
    }


BUNDLE_FORMAT = "sangam-workflow-bundle"


def workflow_bundle(name: str, definition: dict) -> dict:
    """Shareable bundle; owner/webhook secrets never ride along."""
    core = {"name": name, "definition": definition}
    checksum = hashlib.sha256(
        json.dumps(core, sort_keys=True).encode()).hexdigest()
    return {"format": BUNDLE_FORMAT, "version": 1, **core,
            "checksum": checksum,
            "readme": "Import in Sangam: Workflows -> Import bundle. "
                      "Runs manually; no keys or secrets are included."}


def parse_workflow_bundle(bundle: object) -> tuple[str, dict]:
    if not isinstance(bundle, dict) or bundle.get("format") != BUNDLE_FORMAT:
        raise WorkflowError("not a Sangam workflow bundle")
    name = " ".join(str(bundle.get("name") or "").split())[:200]
    definition = bundle.get("definition")
    if not name or not isinstance(definition, dict):
        raise WorkflowError("bundle needs a name and a definition")
    checksum = bundle.get("checksum")
    if checksum:
        core = {"name": bundle.get("name"), "definition": definition}
        actual = hashlib.sha256(
            json.dumps(core, sort_keys=True).encode()).hexdigest()
        if actual != checksum:
            raise WorkflowError("bundle checksum does not match its contents")
    validate_definition(definition)
    return name, definition


def _version_id() -> str:
    return uuid.uuid4().hex[:12]


try:
    from sqlalchemy import DateTime as _DateTime
    from sqlalchemy import Integer as _Integer
    from sqlalchemy import String as _String
    from sqlalchemy import Text as _Text
    from sqlalchemy.orm import Mapped as _Mapped
    from sqlalchemy.orm import mapped_column as _mapped_column

    from .database import Base as _Base

    class WorkflowVersion(_Base):
        """Previous definition snapshot taken on every update."""

        __tablename__ = "workflow_versions"

        id: _Mapped[str] = _mapped_column(_String(12), primary_key=True, default=_version_id)
        workflow_id: _Mapped[str] = _mapped_column(_String(32), index=True)
        user_id: _Mapped[str] = _mapped_column(_String(64), index=True)
        version: _Mapped[int] = _mapped_column(_Integer, default=1)
        name: _Mapped[str] = _mapped_column(_String(200), default="")
        definition_json: _Mapped[str] = _mapped_column(_Text, default="{}")
        created_at: _Mapped[datetime] = _mapped_column(
            _DateTime, default=lambda: datetime.now(UTC).replace(tzinfo=None))
except Exception:  # pragma: no cover - sqlalchemy always present in app
    WorkflowVersion = None  # type: ignore[assignment]
