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
  without re-executing. Inside a run, every internal save step
  (note/calendar/task/email draft/inbox notify/memory/file append)
  carries a stable intent key derived from the logical run + step +
  rendered payload (P15-AUTO-AGENT): a retry or a resume that re-runs
  the step recognises the same intent and does not create it twice,
  while a new run (or an edited step) is a new intent and creates
  anew. External HTTP steps send that key as an ``Idempotency-Key``
  header — dedupe there is the other server's choice, never claimed.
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
  nodes AND polled while a node runs (P12-AUTO-AGENT): a pause or
  cancel interrupts a long Wait/HTTP/loop/agent step or a retry
  backoff promptly instead of waiting for the node boundary. The
  interrupted step stays ``pending`` (marked ``interrupted``; steps
  that may already have applied a side effect say so) and re-runs on
  resume; completed outputs are kept. Cancellation is cooperative —
  a step that never yields to the event loop (pure CPU) or shields
  itself from cancellation still finishes its current await. ``resume_workflow_row`` resumes a
  paused / awaiting_input / failed / interrupted run from its
  checkpoint — succeeded nodes are reused, never re-executed — and
  an ``input_patch`` redirects the remaining nodes' input.
* Audit trail (D-WF-6, SG-0640): every lifecycle transition and
  human decision is recorded as a ``WorkflowRunEvent`` row (actor +
  timestamp); per-node outcomes live in ``node_results_json``.
* P10-AUTO depth: ten more steps over Sangam's own surfaces
  (data_transform, date_time, file_list/file_append, calendar_list,
  note_search, email_list, email_draft — draft only, never sends —
  task_create/task_list); per-step retry with exponential backoff
  (``retry_delay_seconds`` base, delays + attempt errors recorded),
  continue-on-error, and error branches (an edge may carry
  ``on: "error"`` / ``on: "success"``; a failed step with an error
  edge hands the rescue path ``{error, branch: "error"}`` and the
  flow continues instead of dead-lettering). Node results carry
  started/finished/duration for history inspection, and
  ``plan_rerun_from_step`` re-runs one step plus its downstream.
* P11-AUTO-AGENT reliability: a step timeout is a named failure
  (never error "" finalizing as success); a flow that completed via
  continue-on-error / error branches finalizes
  ``succeeded_with_errors``; resume reuses branched/continued failure
  checkpoints instead of re-applying their side effects; history
  snapshots/errors scrub secret-named values; idempotency keys match
  in-flight runs too; event fingerprints key on newest-id/set only
  (reads/deletes/midnight do not fire); the Wait step also takes
  ``until`` (ISO time, same 60s cap — longer waits use a schedule).
* Summary (D-WF-8, SG-0645): ``run_summary`` derives
  completed/failed/skipped/awaiting_input/pending counts from the
  node results + definition, never stored separately.
"""

from __future__ import annotations

import contextvars
import hashlib
import math

import asyncio
import json
import json as _json

from .jsonutil import loads_or
import os
import re
import time as _time
import uuid
from collections import OrderedDict
from datetime import datetime, UTC
from pathlib import Path
from typing import Any

from sqlalchemy import select as _sa_select
from sqlalchemy import update as _sa_update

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
              "note",
              # P9-AUTO: n8n-class builder library (ideas only, own code).
              # Start / Decide / Data / Do / Send steps a beginner can
              # place on the canvas; every one runs through this same
              # engine (validation, timeouts, retries, dead letters).
              "trigger", "switch", "merge", "split", "wait", "set_data",
              "http_request", "notify", "calendar_create", "note_create",
              "email", "diagram", "file_read", "file_write",
              "knowledge_search", "image_generate", "voice_speak",
              # P10-AUTO: depth over Sangam's own surfaces.
              "data_transform", "date_time", "file_list", "file_append",
              "calendar_list", "note_search", "email_list", "email_draft",
              "task_create", "task_list",
              # P13-AUTO-AGENT: reuse a saved workflow as one step.
              "workflow",
              # P17-EXTRACT: read one web page as clean structured
              # content (read-only; SSRF-pinned, robots-respecting).
              "web_extract"}

# P9-AUTO trigger kinds (the Start step + workflow-level trigger).
TRIGGER_KINDS = ("manual", "schedule", "webhook", "email", "calendar",
                 "file", "chat", "form")
EVENT_TRIGGER_KINDS = ("email", "calendar", "file", "chat")
NOTIFY_CHANNELS = ("inbox", "gotify", "ntfy", "webhook")
HTTP_METHODS = ("GET", "POST", "PUT", "PATCH", "DELETE")
MAX_NODES = 100
MAX_WAIT_SECONDS = 60
# P13-STRESS: one rendered template / one loop's total output may not
# amplify a small definition into unbounded memory + history JSON.
# Generous vs established shapes (200k-item loops render ~2M chars).
MAX_RENDER_CHARS = 8_000_000
MAX_LOOP_OUTPUT_CHARS = 16_000_000
# P10-AUTO step vocabularies (plain names, validated at save time).
DATA_TRANSFORM_OPS = ("filter", "sort", "dedupe", "pick", "pluck",
                      "aggregate", "limit", "reverse")
AGGREGATE_FNS = ("sum", "avg", "min", "max", "count")
DATE_TIME_OPS = ("now", "add", "format")
TASK_PRIORITIES = ("low", "medium", "high")
EDGE_ON = ("success", "error")


def validate_workflow_trigger(trigger: Any) -> str | None:
    """Workflow-level trigger: manual | schedule expr | event:<kind>.

    Webhook and form are always available per workflow (token URL /
    app form), so they need no trigger value of their own.
    """
    if not isinstance(trigger, str) or not trigger.strip():
        return ("Choose when this workflow starts: by hand, on a "
                "schedule, or when something happens.")
    value = trigger.strip()
    if value == "manual":
        return None
    if value.startswith("event:"):
        kind = value[len("event:"):]
        if kind in EVENT_TRIGGER_KINDS:
            return None
        return ("That starting event is not one Sangam knows. "
                "Choose a new email, a calendar event, a file "
                "change, or a chat message.")
    from .automations import validate_automation

    return validate_automation(value, "agent")


def workflow_timezone(definition: Any) -> str | None:
    """The workflow's schedule timezone, or None for world time.

    RK-A: a daily workflow could only start at 9:00 world time
    (UTC) — 2:30 in the afternoon in India — with no way to say
    "9:00 my time", while automations already carry a timezone.
    The choice lives in ``definition.settings.timezone`` (an IANA
    name like ``Asia/Kolkata``); empty/absent keeps the old world
    time (UTC) behaviour, labelled as such. A stored name Sangam
    does not know raises plainly instead of silently falling
    back to UTC and starting at the wrong hour.
    """
    settings_block = definition.get("settings") \
        if isinstance(definition, dict) else None
    name = settings_block.get("timezone") \
        if isinstance(settings_block, dict) else None
    if name is None or (isinstance(name, str) and not name.strip()):
        return None
    from .automations import automation_zone

    if not isinstance(name, str) or automation_zone(name) is None:
        raise WorkflowError(
            "That timezone is not one Sangam knows, so this "
            "workflow would start at the wrong time. Choose a "
            "timezone like Asia/Kolkata (India time), or leave "
            "it empty for world time (UTC).")
    return name.strip()


def workflow_next_run(trigger: Any, definition: Any,
                      now: datetime | None = None) -> datetime | None:
    """Next scheduled start (UTC instant), honouring the timezone.

    Manual/event triggers have no scheduled start. An invalid
    stored timezone raises via ``workflow_timezone`` — never a
    silent UTC schedule.
    """
    if not isinstance(trigger, str) or trigger == "manual" \
            or trigger.startswith("event:"):
        return None
    from .automations import parse_schedule

    return parse_schedule(
        trigger, now, tz_name=workflow_timezone(definition))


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
                    f"Step '{node_id}' was meant to give a whole number, but "
                    "what it gave was not one.") from exc
            if not as_float.is_integer():
                raise WorkflowError(
                    f"Step '{node_id}' was meant to give a whole number, but "
                    "what it gave was not one.") from None
            return int(as_float)
    if output_type == "number":
        try:
            number = float(stripped)
        except (TypeError, ValueError) as exc:
            raise WorkflowError(
                f"Step '{node_id}' was meant to give a number, but what "
                    "it gave was not one.") from exc
        # P23-AUTO-AGENT: "nan"/"inf"/"1e999" coerced to non-finite
        # numbers that compare silently and cannot be stored as
        # JSON in run history — the node fails honestly instead.
        if not math.isfinite(number):
            raise WorkflowError(
                f"Step '{node_id}' was meant to give an ordinary "
                "number, but what it gave was not one.")
        return number
    if output_type == "boolean":
        lowered = stripped.lower()
        if lowered in ("true", "1", "yes"):
            return True
        if lowered in ("false", "0", "no"):
            return False
        raise WorkflowError(
            f"Step '{node_id}' was meant to give yes or no, but "
                    "what it gave was neither.")
    if output_type in ("object", "array"):
        try:
            parsed = json.loads(stripped)
        except (ValueError, TypeError) as exc:
            raise WorkflowError(
                f"Step '{node_id}' was meant to give structured data, "
                    "but what it gave could not be read.") from exc
        want = dict if output_type == "object" else list
        if not isinstance(parsed, want):
            raise WorkflowError(
                f"Step '{node_id}' gave structured data in the wrong "
                    "shape for what this step promised.")
        return parsed
    raise WorkflowError(
        f"Step '{node_id}' promises a kind of result Sangam "
        "does not know. Choose text, a number, yes or no, or "
        "structured data.")
# Tool node allowlist: read-only tools only. Write/execute tools are
# excluded from workflows by design — a non-interactive run must never
# silently write files or run shell commands.
TOOL_NODE_TOOLS = {"web_search", "code_map"}
CONDITION_OPS = {"==", "!=", ">", "<", ">=", "<=", "contains",
                 "not_contains", "starts_with", "ends_with",
                 "is_empty", "is_not_empty"}
SAFE_BUILTINS = {"len": len, "str": str, "int": int, "float": float,
                 "abs": abs, "min": min, "max": max, "sorted": sorted}
DEFAULT_TIMEOUT_SECONDS = 30
MAX_RETRIES = 5  # P10-AUTO: was 2; backoff keeps this bounded

# P23-AUTO-AGENT: hyphen is part of a segment — node ids and input
# keys like "my-step"/"user-name" are valid (and what an AI draft
# commonly emits), but the old pattern never matched them, so the
# literal {{...}} text reached the step.
_TEMPLATE_RE = re.compile(r"\{\{\s*([a-zA-Z0-9_.-]+)\s*\}\}")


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


def send_gate_refusal(definition: Any, ack: Any) -> str | None:
    """SB-02 execution-time send gate, or None when authorized.

    Expands subgraphs first so a send step nested in a subgraph
    cannot hide from the gate; an unexpandable definition fails
    closed with the expansion error."""
    from .effect_kernel import (workflow_send_authorized,
                                workflow_send_refusal)

    if not isinstance(definition, dict):
        return workflow_send_refusal(definition)
    try:
        expanded = _expanded(definition)
    except WorkflowError as exc:
        return str(exc)
    if workflow_send_authorized(expanded, ack):
        return None
    return workflow_send_refusal(expanded)


def pat_dangerous_nodes(definition: dict) -> list[str]:
    """Node ids a PAT may not plant in a workflow draft (FIX13-SEC).

    A personal API token may draft a benign manual workflow for the
    owner to review, but these steps carry authority the token
    itself does not have: sending email, running a skill or an
    agent team, writing/appending workspace files, notifying an
    external webhook, invoking another workflow (whose steps are
    not visible here), or spending a saved integration secret as a
    bearer token to a caller-chosen URL. Planting one in a draft
    the owner later enables — or running it through the webhook
    credential a create response used to hand the token — would
    launder that authority. Draft-mode email, inbox notify and
    plain http steps without a saved secret stay allowed.
    """
    try:
        nodes = _expanded(definition).get("nodes") or []
    except WorkflowError:
        return ["<unexpandable>"]
    dangerous: list[str] = []
    for node in nodes:
        if not isinstance(node, dict):
            continue
        ntype = node.get("type")
        config = node.get("config") if isinstance(
            node.get("config"), dict) else {}
        bad = (
            ntype in ("skill", "agent", "file_write", "file_append",
                      "workflow")
            or (ntype == "email" and config.get("mode") == "send")
            or (ntype == "notify"
                and config.get("channel", "inbox") != "inbox")
            or (ntype == "http_request"
                and bool(config.get("integration_id")
                         or config.get("secret_ref"))))
        if bad:
            dangerous.append(str(node.get("id") or ntype))
    return dangerous


def validate_definition(definition: dict) -> list[str]:
    """Validate a workflow definition. Returns node ids in topo order.

    Raises WorkflowError on: non-dict definition, empty/missing nodes,
    duplicate node ids, unknown node type, edge to an unknown node,
    self-edge, or a cycle.
    """
    if not isinstance(definition, dict):
        raise WorkflowError("This workflow could not be read. Open it in the builder and save it again.")
    definition = _expanded(definition)
    nodes = definition.get("nodes")
    if not isinstance(nodes, list) or not nodes:
        raise WorkflowError("Add at least one step, then save the workflow again.")
    if len(nodes) > MAX_NODES:
        raise WorkflowError(f"A workflow can have at most {MAX_NODES} steps. Split it into smaller workflows.")
    settings_block = definition.get("settings")
    if settings_block is not None:
        if not isinstance(settings_block, dict):
            raise WorkflowError("The workflow settings could not be read. Open the workflow and save it again.")
        cap = settings_block.get("max_runs_per_day")
        if cap is not None and (not isinstance(cap, int)
                                or isinstance(cap, bool)
                                or not 1 <= cap <= 10_000):
            raise WorkflowError(
                "The daily run limit must be a whole number from 1 to 10,000.")
        # RK-A: refuse an unknown schedule timezone at save time
        # in plain words, never silently schedule in UTC.
        workflow_timezone(definition)
    edges = definition.get("edges", [])
    if not isinstance(edges, list):
        raise WorkflowError("The connections between steps could not be read. Open the workflow and save it again.")
    if len(edges) > 5_000:
        raise WorkflowError("A workflow can have at most 5,000 connections between steps.")
    seen: set[str] = set()
    by_id: dict[str, dict] = {}
    for node in nodes:
        if not isinstance(node, dict) or not isinstance(node.get("id"), str) or not node["id"].strip():
            raise WorkflowError("Every step needs a name. Name the unnamed step, then save again.")
        if node["id"] in seen:
            raise WorkflowError(f"Two steps are both named '{node['id']}'. Give each step its own name.")
        if not isinstance(node.get("type"), str) or node["type"] not in NODE_TYPES:
            raise WorkflowError(f"Step '{node['id']}' is a kind of step Sangam does not know. Replace it with a step from the list.")
        config = node.get("config", {})
        if not isinstance(config, dict):
            raise WorkflowError(f"The settings for step '{node['id']}' could not be read. Open that step and save it again.")
        retries = node.get("retries", 0)
        if not isinstance(retries, int) or isinstance(retries, bool) \
                or not 0 <= retries <= MAX_RETRIES:
            raise WorkflowError(f"Step '{node['id']}' can try again at most {MAX_RETRIES} times. Choose a number from 0 to {MAX_RETRIES}.")
        retry_delay = node.get("retry_delay_seconds")
        if retry_delay is not None and (
                not isinstance(retry_delay, (int, float))
                or isinstance(retry_delay, bool)
                or not 0 <= retry_delay <= 60):
            raise WorkflowError(
                f"Step '{node['id']}' must wait between 0 and 60 "
                "seconds before trying again (each later try "
                "waits twice as long).")
        timeout = node.get("timeout_seconds", DEFAULT_TIMEOUT_SECONDS)
        if not isinstance(timeout, (int, float)) \
                or isinstance(timeout, bool) or not 1 <= timeout <= 300:
            raise WorkflowError(f"Step '{node['id']}' must be given between 1 and 300 seconds to finish.")
        # P9-AUTO: what happens when this step fails after retries.
        if node.get("on_error", "stop") not in ("stop", "continue", "branch"):
            raise WorkflowError(
                f"For step '{node['id']}', choose what happens if it "
                "fails: stop the workflow, carry on anyway, or "
                "follow the failure path.")
        if node["type"] == "transform" and (
            not isinstance(config.get("op"), str) or config["op"] not in TRANSFORM_OPS
        ):
            raise WorkflowError(f"Step '{node['id']}' can make text upper case, lower case, reversed, trimmed, or title case. Choose one of those.")
        _validate_new_node(node)
        seen.add(node["id"])
        by_id[node["id"]] = node
    indegree: dict[str, int] = {nid: 0 for nid in seen}
    outgoing: dict[str, list[str]] = {nid: [] for nid in seen}
    for edge in edges:
        if not isinstance(edge, dict) or not all(isinstance(edge.get(key), str) for key in ("from", "to")):
            raise WorkflowError("Every connection must join two steps. Remove the incomplete connection, then save again.")
        if edge["from"] not in seen or edge["to"] not in seen:
            raise WorkflowError("A connection points to a step that is no longer there. Remove that connection, then save again.")
        if edge["from"] == edge["to"]:
            raise WorkflowError(f"Step '{edge['from']}' is connected to itself. Remove that connection, then save again.")
        if edge.get("on") is not None and edge["on"] not in EDGE_ON:
            raise WorkflowError(
                "A connection can follow success or failure. "
                "Choose one of those, or leave it as a normal "
                "connection.")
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
        raise WorkflowError("These steps loop back on themselves, so the workflow would never finish. Remove one connection in the loop.")
    return order


def _lookup(path: str, context: dict) -> Any:
    found, value = _lookup_present(path, context)
    return value if found else ""


def _lookup_present(path: str, context: dict) -> tuple[bool, Any]:
    """(present, value) for a dotted path; list items by index.

    P23-AUTO-AGENT: ``{{nodes.a.items.1}}`` resolved to "" — a list
    output could not be addressed at all. A numeric segment indexes
    a list (in range only); dict keys keep priority, so a dict with
    a "1" key still reads its own value.
    """
    cur: Any = context
    for part in path.split("."):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        elif isinstance(cur, list) and part.isdigit() \
                and int(part) < len(cur):
            cur = cur[int(part)]
        else:
            return False, None
    return True, cur


def render_template(template: str, run_input: dict, node_outputs: dict,
                    extra: dict | None = None) -> str:
    """Render ``{{input.x}}`` / ``{{nodes.<id>}}`` placeholders.

    ``extra`` adds top-level names (used by the loop node for
    ``{{item}}`` / ``{{item_index}}``).
    """
    context = {"input": run_input, "nodes": node_outputs, **(extra or {})}
    rendered_chars = [0]

    def _replace(match: re.Match) -> str:
        value = _lookup(match.group(1), context)
        text = (json.dumps(value) if isinstance(value, (dict, list))
                else str(value) if value is not None else "")
        rendered_chars[0] += len(text)
        if rendered_chars[0] > MAX_RENDER_CHARS:
            # P13-STRESS: repeated placeholders over one large output
            # amplified without bound; refuse before building it all.
            raise WorkflowError(
                f"rendered text is too large (over "
                f"{MAX_RENDER_CHARS:,} characters) — split the step "
                "or pass less data between steps")
        return text

    # Only placeholder expansion is capped: literal template text is
    # already bounded by the definition the author sent (a 2M-item
    # loop's items JSON is legitimately ~15M chars — P12 pause test).
    return _TEMPLATE_RE.sub(_replace, template or "")


def _unresolved_template_refs(node: dict, run_input: dict,
                              node_outputs: dict) -> list[str]:
    """Template refs in a step that resolve to nothing (P13).

    ``{{input.typo}}`` / ``{{nodes.ghost}}`` render as "" — sometimes
    intended, often a typo, and previously invisible in run history
    (the step "succeeded" with empty text and debugging meant
    guessing). The step still runs; its history record now names the
    missing references. A present-but-empty value is the user's data
    and is NOT flagged. Loop ``{{item}}``/``{{item_index}}`` are
    supplied per iteration, never flagged.
    """
    # Walk config strings (never json.dumps the whole config: a loop
    # step's items can be megabytes of data, and scanning it would
    # delay the step itself). Very long strings are data, not
    # templates, and are skipped.
    texts: list[str] = []

    def _collect(value: Any) -> None:
        if isinstance(value, str):
            if len(value) <= 20_000:
                texts.append(value)
        elif isinstance(value, dict):
            for item in value.values():
                _collect(item)
        elif isinstance(value, list):
            for item in value:
                _collect(item)

    _collect(node.get("config") or {})
    if node.get("run_if") is not None:
        texts.append(str(node["run_if"]))
    blob = " ".join(texts)
    context = {"input": run_input or {}, "nodes": node_outputs or {}}
    unresolved: list[str] = []
    for ref in sorted(set(_TEMPLATE_RE.findall(blob))):
        if ref.split(".")[0] in ("item", "item_index"):
            continue
        if not _lookup_present(ref, context)[0]:
            unresolved.append(ref)
    return unresolved


def _validate_new_node(node: dict) -> None:
    """Per-type config validation for Batch 3 node types."""
    ntype, config, nid = node["type"], node.get("config") or {}, node["id"]
    if ntype == "llm" and not config.get("prompt"):
        raise WorkflowError(f"Step '{nid}' needs a prompt telling the model what to do.")
    if ntype == "agent" and not config.get("team"):
        raise WorkflowError(f"Step '{nid}' needs an agent team to run.")
    if ntype == "tool" and (not isinstance(config.get("tool"), str) or config["tool"] not in TOOL_NODE_TOOLS):
        raise WorkflowError(f"Step '{nid}' can search the web or map the code. Choose one of those.")
    if ntype == "code" and not config.get("expression"):
        raise WorkflowError(f"Step '{nid}' needs the calculation it should work out.")
    if ntype == "condition":
        if not isinstance(config.get("op"), str) or config["op"] not in CONDITION_OPS:
            raise WorkflowError(f"Step '{nid}' needs a comparison Sangam knows, such as equal to, greater than, or contains.")
        if "left" not in config or "right" not in config:
            raise WorkflowError(f"Step '{nid}' needs both things it should compare.")
    if ntype == "loop":
        if not config.get("items") or not config.get("item_template"):
            raise WorkflowError(f"Step '{nid}' needs the list to go through and what to do with each item.")
        # Default stays generous: long loops are an established shape
        # (they yield to the event loop); max_items is the author's
        # own tighter guard when they want one.
        max_items = config.get("max_items", 2_000_000)
        if not isinstance(max_items, int) or isinstance(max_items, bool) \
                or not 1 <= max_items <= 5_000_000:
            raise WorkflowError(
                f"Step '{nid}' can go through at most 5,000,000 items.")
    if ntype == "crawl":
        if not config.get("url"):
            raise WorkflowError(f"Step '{nid}' needs the web address to start from.")
        try:
            max_pages = int(config.get("max_pages", 5))
            max_depth = int(config.get("max_depth", 1))
        except (TypeError, ValueError, OverflowError) as exc:
            raise WorkflowError(f"Step '{nid}' needs whole numbers for how many pages to visit and how deep to go.") from exc
        if not 1 <= max_pages <= 20:
            raise WorkflowError(f"Step '{nid}' can visit between 1 and 20 pages.")
        if not 0 <= max_depth <= 2:
            raise WorkflowError(f"Step '{nid}' can follow links up to 2 levels deep.")
    if ntype == "web_extract" and not str(config.get("url") or "").strip():
        raise WorkflowError(f"Step '{nid}' needs the web address to read.")
    if ntype == "extract" and not (config.get("pattern") or config.get("json_path")):
        raise WorkflowError(f"Step '{nid}' needs to say what to pull out of the text.")
    if ntype == "workflow":
        # P13-AUTO-AGENT sub-workflow reuse: the child is resolved at
        # run time (owner-scoped, must be enabled); validation covers
        # the shape so a step with no target cannot be saved.
        if not isinstance(config.get("workflow_id"), str) \
                or not config["workflow_id"].strip():
            raise WorkflowError(
                f"Step '{nid}' needs a saved workflow to run as "
                "this step.")
        if config.get("input") is not None \
                and not isinstance(config["input"], dict):
            raise WorkflowError(
                f"The inputs for step '{nid}' could not be read. "
                "Give each input a name and a value.")
    if ntype == "extract" and config.get("pattern"):
        from .resource_limits import USER_REGEX_MAX_PATTERN_CHARS  # noqa: PLC0415 — lazy: leaf bound

        pattern = config["pattern"]
        if not isinstance(pattern, str) \
                or len(pattern) > USER_REGEX_MAX_PATTERN_CHARS:
            raise WorkflowError(
                f"The search pattern in step '{nid}' is too long. "
                f"Keep it under {USER_REGEX_MAX_PATTERN_CHARS} "
                "characters.")
        try:
            re.compile(pattern)
        except re.error as exc:
            raise WorkflowError(
                f"The search pattern in step '{nid}' could not be understood. Check it and try again.") from exc
    if ntype == "note" and not str(config.get("text") or "").strip():
        raise WorkflowError(f"Step '{nid}' needs a note saying why this step is here.")
    if ntype == "human_input" and not config.get("prompt"):
        raise WorkflowError(f"Step '{nid}' needs the question to ask the person.")
    if ntype == "skill":
        # SG-0103: typed skill I/O. The skill itself is resolved at run
        # time (the registry may gain skills after the definition is
        # saved), so validation here covers only the node shape; an
        # unknown skill or a parameter-schema mismatch fails the node
        # at run time with a dead letter.
        if not isinstance(config.get("skill"), str) or not config["skill"].strip():
            raise WorkflowError(f"Step '{nid}' needs a skill to run.")
        if "params" in config and not isinstance(config["params"], dict):
            raise WorkflowError(f"The inputs for step '{nid}' could not be read. Give each input a name and a value.")
        output_type = config.get("output_type", "string")
        if output_type not in SKILL_OUTPUT_TYPES:
            raise WorkflowError(
                f"Step '{nid}' must promise text, a whole number, a number, yes or no, or structured data.")
    # --- P9-AUTO builder library ---
    if ntype == "trigger" and config.get("kind", "manual") not in TRIGGER_KINDS:
        raise WorkflowError(
            f"Step '{nid}' must start by hand, on a schedule, "
            "or when something happens.")
    if ntype == "set_data" and not isinstance(config.get("fields"), dict):
        raise WorkflowError(f"Step '{nid}' needs the named values it should set.")
    if ntype == "switch":
        if "value" not in config or not isinstance(config.get("cases"), list) \
                or not config["cases"]:
            raise WorkflowError(f"Step '{nid}' needs a value to check and at least one case to match it against.")
        for case in config["cases"]:
            if not isinstance(case, dict) or "equals" not in case \
                    or not str(case.get("label") or "").strip():
                raise WorkflowError(
                    f"Every case in step '{nid}' needs a value to match and a name.")
    if ntype == "split" and not (config.get("source") or config.get("items")):
        raise WorkflowError(f"Step '{nid}' needs the list it should split up.")
    if ntype == "wait":
        until = config.get("until")
        if until is not None and str(until).strip():
            # P11-AUTO-AGENT wait-until: an ISO time (template allowed,
            # resolved at run time). A literal that does not parse is
            # refused at save time, not discovered mid-run.
            if "{{" not in str(until) and _parse_wait_until(str(until)) is None:
                raise WorkflowError(
                    f"Step '{nid}' needs a clear date and time to "
                    "wait until, or a number of seconds to wait.")
        else:
            try:
                seconds = float(config.get("seconds", 0))
            except (TypeError, ValueError) as exc:
                raise WorkflowError(f"Step '{nid}' needs a number of seconds to wait.") from exc
            if isinstance(config.get("seconds"), bool) \
                    or not 0 <= seconds <= MAX_WAIT_SECONDS:
                raise WorkflowError(
                    f"Step '{nid}' can wait at most {MAX_WAIT_SECONDS} "
                    "seconds.")
    if ntype == "http_request":
        if config.get("method", "GET") not in HTTP_METHODS:
            raise WorkflowError(
                f"Step '{nid}' must read, add, replace, update, or "
                "delete at the web address. Choose one of those.")
        if not str(config.get("url") or "").strip():
            raise WorkflowError(f"Step '{nid}' needs the web address to call.")
        if "headers" in config and not isinstance(config["headers"], dict):
            raise WorkflowError(f"The extra details for step '{nid}' could not be read. Give each one a name and a value.")
    if ntype == "notify":
        if config.get("channel", "inbox") not in NOTIFY_CHANNELS:
            raise WorkflowError(
                f"Step '{nid}' must send its message to the inbox "
                "or to a notification service you set up.")
        if config.get("channel") in ("ntfy", "webhook") \
                and not str(config.get("url") or "").strip():
            raise WorkflowError(
                f"Step '{nid}' needs the address of the "
                "notification service it should send to.")
        if not (config.get("title") or config.get("message")):
            raise WorkflowError(f"Step '{nid}' needs a title or a message to send.")
    if ntype == "calendar_create" and not (
            config.get("title") and config.get("starts_at")):
        raise WorkflowError(
            f"Step '{nid}' needs an event title and the time "
            "it starts.")
    if ntype == "note_create" and not (config.get("title") or config.get("body")):
        raise WorkflowError(f"Step '{nid}' needs a title or some text for the note.")
    if ntype == "email":
        if not (config.get("to") and config.get("subject")):
            raise WorkflowError(f"Step '{nid}' needs who the email goes to and a subject.")
        mode = config.get("mode", "draft")
        if mode not in ("draft", "send"):
            raise WorkflowError(f"Step '{nid}' must either write a draft or send the email. Choose one.")
        # Sending is the automation the user built — their instruction —
        # but it must be an explicit, separate confirmation in the step,
        # never the accidental default.
        if mode == "send" and config.get("confirm_send") is not True:
            raise WorkflowError(
                f"Step '{nid}' would send email by itself. "
                "Confirm that clearly in the step, or keep it "
                "as a draft you send yourself.")
    if ntype == "diagram" and not str(config.get("source") or "").strip():
        raise WorkflowError(f"Step '{nid}' needs the diagram to draw.")
    if ntype in ("file_read", "file_write") \
            and not str(config.get("path") or "").strip():
        raise WorkflowError(f"Step '{nid}' needs the file it should use.")
    if ntype == "knowledge_search" and not str(config.get("query") or "").strip():
        raise WorkflowError(f"Step '{nid}' needs what to search for.")
    if ntype == "image_generate" and not str(config.get("prompt") or "").strip():
        raise WorkflowError(f"Step '{nid}' needs a description of the image to make.")
    if ntype == "voice_speak" and not str(config.get("text") or "").strip():
        raise WorkflowError(f"Step '{nid}' needs the words to speak.")
    # --- P10-AUTO depth steps ---
    if ntype == "data_transform":
        if config.get("op") not in DATA_TRANSFORM_OPS:
            raise WorkflowError(
                f"Step '{nid}' can filter, sort, remove repeats, "
                "pick fields, take one field, summarise, limit, "
                "or reverse the data. Choose one of those.")
        if config["op"] in ("filter", "sort", "pluck") \
                and not str(config.get("field") or "").strip() \
                and config["op"] != "sort":
            raise WorkflowError(
                f"Step '{nid}' needs the field it should work "
                "on.")
        if config["op"] == "filter" and config.get("compare", "==") \
                not in CONDITION_OPS:
            raise WorkflowError(
                f"Step '{nid}' needs a comparison Sangam knows, "
                "such as equal to, greater than, or contains.")
        if config["op"] == "pick" and not (
                isinstance(config.get("fields"), list) and config["fields"]):
            raise WorkflowError(
                f"Step '{nid}' needs the fields it should keep.")
        if config["op"] == "aggregate" and config.get("fn", "count") \
                not in AGGREGATE_FNS:
            raise WorkflowError(
                f"Step '{nid}' can add up, average, or take the "
                "smallest, largest, or count of the values. "
                "Choose one of those.")
        if config["op"] == "limit":
            limit = config.get("limit", 10)
            if not isinstance(limit, int) or isinstance(limit, bool) \
                    or not 0 <= limit <= 10_000:
                raise WorkflowError(
                    f"Step '{nid}' can keep at most 10,000 items.")
    if ntype == "date_time":
        if config.get("op", "now") not in DATE_TIME_OPS:
            raise WorkflowError(
                f"Step '{nid}' can give the current time, add to "
                "a date, or format a date. Choose one of those.")
        for key in ("days", "hours", "minutes"):
            value = config.get(key, 0)
            if not isinstance(value, (int, float)) \
                    or isinstance(value, bool) or not -3660 <= value <= 3660:
                raise WorkflowError(
                    f"Step '{nid}' can move a date by at most 3,660 "
                    "days, hours, or minutes at a time.")
    if ntype == "file_list":
        limit = config.get("limit", 100)
        if not isinstance(limit, int) or isinstance(limit, bool) \
                or not 1 <= limit <= 500:
            raise WorkflowError(f"Step '{nid}' can list between 1 and 500 files.")
    if ntype == "file_append" and not str(config.get("path") or "").strip():
        raise WorkflowError(f"Step '{nid}' needs the file it should add to.")
    if ntype == "calendar_list":
        days = config.get("days_ahead", 7)
        limit = config.get("limit", 20)
        if not isinstance(days, int) or isinstance(days, bool) \
                or not 0 <= days <= 3650:
            raise WorkflowError(
                f"Step '{nid}' can look up to 3,650 days ahead.")
        if not isinstance(limit, int) or isinstance(limit, bool) \
                or not 1 <= limit <= 100:
            raise WorkflowError(f"Step '{nid}' can show between 1 and 100 events.")
    if ntype in ("note_search", "email_list", "task_list"):
        limit = config.get("limit", 20)
        if not isinstance(limit, int) or isinstance(limit, bool) \
                or not 1 <= limit <= 100:
            raise WorkflowError(f"Step '{nid}' can show between 1 and 100 results.")
    if ntype == "email_draft":
        if not (config.get("to") and config.get("subject")):
            raise WorkflowError(f"Step '{nid}' needs who the draft goes to and a subject.")
        if config.get("mode") not in (None, "draft"):
            raise WorkflowError(
                f"Step '{nid}' only writes a draft for you to "
                "review and send yourself. It never sends.")
    if ntype == "task_create":
        if not str(config.get("title") or "").strip():
            raise WorkflowError(f"Step '{nid}' needs a title for the task.")
        if config.get("priority", "medium") not in TASK_PRIORITIES:
            raise WorkflowError(
                f"Step '{nid}' needs a low, medium, or high "
                "priority for the task.")
    if ntype == "llm" and config.get("output_format", "text") not in ("text", "json"):
        raise WorkflowError(f"Step '{nid}' must ask the model for plain text or structured data.")


def _truthy(text: str) -> bool:
    return text.strip().lower() not in ("", "false", "0", "no", "none", "null")


def _parse_wait_until(text: str):
    """ISO datetime for wait-until, or None. Naive means UTC."""
    try:
        parsed = datetime.fromisoformat(text.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def _error_text(exc: BaseException, *, node_id: str | None = None,
                timeout: float | None = None) -> str:
    """Honest, non-empty, secret-scrubbed error text for history.

    P11-AUTO-AGENT: ``str(asyncio.TimeoutError())`` is "" — a timed-out
    step recorded error "" and the run finalized as succeeded. A
    timeout now names the step and its limit; any other empty-message
    exception names its type. Secret-bearing text (a URL query token,
    an Authorization echo) is scrubbed before it is persisted.
    """
    if isinstance(exc, TimeoutError):
        where = f"Step '{node_id}' " if node_id else "Step "
        limit = f" after {timeout:g}s" if timeout else ""
        text = f"{where}timed out{limit}."
    else:
        text = str(exc).strip() or (
            "This step could not finish. Check the step "
            "and try again.")
    return _scrub_secret_text(text)[0][:500]


def _plain_failure_text(exc: BaseException) -> str:
    """Plain words for a run that failed before starting.

    Sangam's own workflow refusals are already plain; a raw
    database/library failure becomes one plain sentence
    instead of leaking internals into run history and the
    notification (P51B117-F, the automation precedent).
    """
    if isinstance(exc, WorkflowError) and str(exc).strip():
        return _scrub_secret_text(str(exc).strip())[0][:500]
    return ("Open the workflow, check its settings, and "
            "try again. If it keeps failing, restart Sangam.")


def _control_error_kind(error: Any, results: Any) -> str | None:
    """Control sentinel kind for an execute_definition error, or None.

    P26-AUTO-AGENT: ``paused:<node>`` / ``cancelled:<node>`` /
    ``awaiting_input:<node>`` are control sentinels, but a node
    failure's error text can start the same way ("paused: upstream
    maintenance" from a provider). The sentinel is only honoured
    when the checkpoint evidence agrees: the named node's result is
    pending (pause/cancel) or awaiting_input. Anything else is an
    ordinary failure and keeps its error text.
    """
    if not isinstance(error, str) or not isinstance(results, dict):
        return None
    for kind, status in (("awaiting_input", "awaiting_input"),
                         ("paused", "pending"),
                         ("cancelled", "pending")):
        prefix = f"{kind}:"
        if error.startswith(prefix):
            result = results.get(error[len(prefix):])
            if isinstance(result, dict) \
                    and result.get("status") == status:
                return kind
            return None
    return None


# --- Cross-workspace run controls (D-WF-4, SG-0635) -----------------------
# In-process flags for running workflow runs, same pattern as media-job
# cancel (SG-0429): the control endpoint adds the id, the executor
# checks between nodes and clears the flag when it observes it. A flag
# that arrives after the run's last check lingers, but the run is
# terminal by then and a resume creates a NEW run row (new id), so a
# stale entry can never affect a later run.
# FIX17-SPEED: bounded LRUs — stale flags for terminal runs
# otherwise accumulated for the process life. The cap is far
# above any plausible concurrent-run count, so eviction only
# ever drops long-stale flags.
_PAUSED_WORKFLOW_RUNS: OrderedDict[str, None] = OrderedDict()
_CANCELLED_WORKFLOW_RUNS: OrderedDict[str, None] = OrderedDict()
_WORKFLOW_RUN_CONTROLS_MAX = 4096


def _remember_run_control(store: OrderedDict, run_id: str) -> None:
    store[run_id] = None
    store.move_to_end(run_id)
    while len(store) > _WORKFLOW_RUN_CONTROLS_MAX:
        store.popitem(last=False)


def request_workflow_run_pause(run_id: str) -> None:
    """Flag a running workflow run for cooperative pause (D-WF-4)."""
    _remember_run_control(_PAUSED_WORKFLOW_RUNS, run_id)


def request_workflow_run_cancel(run_id: str) -> None:
    """Flag a running/paused workflow run for cooperative stop (D-WF-4)."""
    _remember_run_control(_CANCELLED_WORKFLOW_RUNS, run_id)


def is_workflow_run_pause_requested(run_id: str) -> bool:
    return run_id in _PAUSED_WORKFLOW_RUNS


def is_workflow_run_cancel_requested(run_id: str) -> bool:
    return run_id in _CANCELLED_WORKFLOW_RUNS


def _clear_workflow_run_pause(run_id: str) -> None:
    _PAUSED_WORKFLOW_RUNS.pop(run_id, None)


def _clear_workflow_run_cancel(run_id: str) -> None:
    _CANCELLED_WORKFLOW_RUNS.pop(run_id, None)


def clear_workflow_run_controls(run_id: str) -> None:
    """Drop stale control flags for a run (used on resume/replay)."""
    _clear_workflow_run_pause(run_id)
    _clear_workflow_run_cancel(run_id)


def workflow_run_stop_probe(run_id: str):
    """Non-consuming pause/cancel probe for one run (P12-AUTO-AGENT).

    ``execute_definition`` polls this while a step runs; unlike the
    boundary ``should_stop`` it never clears the flag, so a stop that
    lands just as a step completes is still honoured at the next
    boundary. Cancel wins over pause. The executor clears the flags
    when the run settles.
    """
    def probe() -> str | None:
        if run_id in _CANCELLED_WORKFLOW_RUNS:
            return "cancel"
        if run_id in _PAUSED_WORKFLOW_RUNS:
            return "pause"
        return None

    return probe


# How often a running step is checked for a pause/cancel request.
# 50 ms keeps the stop feeling instant without busy-polling; the check
# itself is two set lookups.
STOP_POLL_SECONDS = 0.05

# Step types whose effect may already have landed before a stop
# interrupts them (a draft saved, a webhook sent, model budget spent).
# Their interrupted history record says so plainly, because resume
# re-runs the step and the effect may happen twice. Read-only steps
# (http_fetch, crawl, lists/searches, the tool node's read-only
# allowlist) and pure transforms are not listed.
MAY_HAVE_APPLIED_NODE_TYPES = frozenset({
    "memory_save", "llm", "agent", "skill", "http_request", "notify",
    "calendar_create", "note_create", "email", "file_write",
    "image_generate", "voice_speak", "file_append", "email_draft",
    "task_create", "workflow",
})

# P15-AUTO-AGENT bounded idempotency: step types whose effect Sangam
# itself controls, so a retry/resume of the same intent is recognised
# and NOT applied twice. The intent key is a hash of (logical-run
# scope, step id, type, rendered payload): the same run retrying or
# resuming derives the same key; a new run, a replay, a re-run-from-
# step, or an edited step (different rendered payload) derives a new
# one and creates anew, exactly as the author asked. Internal rows
# use the key as (part of) their primary key / existing dedup column,
# so no new table is needed. What stays honestly unpreventable:
# llm/agent/skill/image/voice spend, Gotify pushes, and any external
# server that ignores the Idempotency-Key header http_request/notify
# now send.
INTENT_DEDUPED_NODE_TYPES = frozenset({
    "memory_save", "calendar_create", "note_create", "email",
    "file_write", "file_append", "email_draft", "task_create",
    "workflow",
})

# The logical-run scope for intent keys. A contextvar (not a _run_node
# parameter) so the step signature every wrapper/monkeypatch already
# uses is unchanged, and parallel runs in one process never share a
# scope. execute_definition sets it; a direct _run_node call (Test
# this step) has no scope and keeps the old random-id behaviour —
# each explicit test is a new intent.
_INTENT_SCOPE: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "sangam_workflow_intent_scope", default=None)

# A resumed run row carries its inherited scope in the existing
# idempotency_key column under this prefix: resume is the same
# logical operation, so its steps must derive the original run's
# intent keys. Replay / re-run-from-step rows get no such key — they
# are explicit new executions with their own scope (their run id).
_RESUME_SCOPE_PREFIX = "sangam-resume-scope:"


def intent_scope_for_run(run: Any) -> str:
    """The intent scope a run row executes under (P15-AUTO-AGENT)."""
    key = str(getattr(run, "idempotency_key", "") or "")
    if key.startswith(_RESUME_SCOPE_PREFIX):
        inherited = key[len(_RESUME_SCOPE_PREFIX):].strip()
        if inherited:
            return inherited
    return str(run.id)


def _intent_key(node: dict, payload: Any) -> str | None:
    """Stable intent key for one step effect, or None without a scope.

    ``payload`` is the rendered effect (title/body/recipients/…), so
    editing the step or redirecting the input before resume is a new
    intent, while an unchanged retry/resume is the same one.
    """
    scope = _INTENT_SCOPE.get()
    if not scope:
        return None
    material = json.dumps(
        {"scope": scope, "node": node.get("id"),
         "type": node.get("type"), "payload": payload},
        sort_keys=True, default=str)
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


def _retry_history_note(node: dict) -> str | None:
    """Plain history note for a retried may-have-applied step.

    P14 labelled every such retry "may now exist twice". P15 prevents
    the duplicate where Sangam controls the surface, sends a stable
    Idempotency-Key where the other side decides, and keeps the
    honest warning only where exactly-once is impossible here.
    """
    ntype = node["type"]
    if ntype not in MAY_HAVE_APPLIED_NODE_TYPES:
        return None
    config = node.get("config") or {}
    if ntype in INTENT_DEDUPED_NODE_TYPES or (
            ntype == "notify"
            and config.get("channel", "inbox") == "inbox"):
        return ("This step was retried after a failure. Sangam checks "
                "for the same save before creating, so a retry does "
                "not make a duplicate.")
    if ntype == "http_request" or (
            ntype == "notify"
            and config.get("channel") in ("ntfy", "webhook")):
        return ("This step was retried after a failure. Sangam sent "
                "the same Idempotency-Key on every attempt, so the "
                "other side can recognise the retry — whether it "
                "does is up to that server.")
    return ("This step was retried after a failure. An earlier "
            "attempt may already have done something (like saving "
            "or sending), so that may now exist twice.")


async def _existing_or_commit(db: Any, row: Any, model: Any,
                              row_id: str, user_id: str | None):
    """Commit ``row``, or return the identical-intent row already there.

    Returns (row, deduplicated). The pre-check in each handler covers
    the ordinary retry; this covers the race where two attempts of
    the same intent commit at once — the deterministic primary key
    makes the second commit fail, and it then reads the winner.
    A row owned by someone else is never returned or touched.
    """
    db.add(row)
    try:
        await db.commit()
    except Exception:
        await db.rollback()
        existing = await db.get(model, row_id)
        if existing is not None and existing.user_id == user_id:
            return existing, True
        raise
    await db.refresh(row)
    return row, False


async def _draft_for_intent(  # noqa: PLR0913,PLR0917 — identity + rendered draft fields
        db: Any, node: dict, user_id: str,
        to_list: list, subject: str, body: str,
        mode: str):
    """The email draft for one step intent (P15-AUTO-AGENT).

    Returns (draft, deduplicated, account). A retry/resume finds the
    draft it already saved; if that draft was already sent, the
    caller must not send again. An unsent draft from an interrupted
    send-mode step is completed by the caller, not duplicated.
    Draft-only steps never send — there is no send path here at all.
    """
    from .email_inbox import EmailAccount, EmailDraft

    account = (await db.execute(
        _sa_select(EmailAccount).where(EmailAccount.user_id == user_id)
    )).scalars().first()
    key = _intent_key(node, {"user_id": user_id, "to": to_list,
                             "subject": subject, "body": body,
                             "mode": mode})
    if key:
        draft = await db.get(EmailDraft, key[:12])
        if draft is not None and draft.user_id == user_id:
            return draft, True, account
        draft = EmailDraft(
            id=key[:12], user_id=user_id,
            to_json=json.dumps(to_list), subject=subject, body=body,
            source="automation", status="draft")
        if account is not None:
            draft.account_id = account.id
        draft, deduplicated = await _existing_or_commit(
            db, draft, EmailDraft, key[:12], user_id)
        return draft, deduplicated, account
    draft = EmailDraft(
        user_id=user_id, to_json=json.dumps(to_list), subject=subject,
        body=body, source="automation", status="draft")
    if account is not None:
        draft.account_id = account.id
    db.add(draft)
    await db.commit()
    await db.refresh(draft)
    return draft, False, account


def _append_once(path: Any, content: str, key: str | None,
                 display_path: str) -> dict:
    """Append ``content`` once per intent (P15-AUTO-AGENT).

    Appending has no primary key to lean on, so a tiny ledger record
    per intent lives in ``<workspace>/.sangam-intents/`` (hash + sizes
    only, never the content; records older than 30 days are pruned).
    The record is written ``pending`` with the file size before the
    append, then ``done`` after it. A retry/resume that finds
    ``done`` appends nothing; one that finds ``pending`` (a crash or
    stop mid-append) checks the bytes: a completed append is
    recognised, a partial append is finished with only the missing
    remainder, and a file that changed some other way in between is
    appended to honestly with a note — never silently guessed.
    Without an intent key (Test this step) it appends as before.
    """
    from .config import settings

    encoded = content.encode("utf-8")
    if not key:
        with path.open("ab") as handle:
            handle.write(encoded)
        return {"path": display_path, "bytes": len(encoded),
                "size": path.stat().st_size}
    root = Path(settings.WORKSPACE_ROOT).resolve()
    ledger_dir = root / ".sangam-intents"
    ledger_dir.mkdir(parents=True, exist_ok=True)
    # Bounded housekeeping: intent records only need to outlive a
    # run's retries/resume window.
    try:
        cutoff = _time.time() - 30 * 24 * 3600
        for stale in list(ledger_dir.glob("*.json"))[:1000]:
            if stale.stat().st_mtime < cutoff:
                stale.unlink(missing_ok=True)
    except OSError:
        pass  # housekeeping never blocks the append
    record_path = ledger_dir / f"{key}.json"
    try:
        record = json.loads(record_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        record = None
    rel = path.relative_to(root).as_posix() \
        if root in path.parents or path.parent == root else str(path)
    if isinstance(record, dict) and record.get("path") == rel:
        size_now = path.stat().st_size if path.is_file() else 0
        if record.get("state") == "done":
            return {"path": display_path, "bytes": len(encoded),
                    "size": size_now, "deduplicated": True}
        if record.get("state") == "pending":
            size_before = int(record.get("size_before") or 0)
            landed = size_now - size_before
            if 0 <= landed <= len(encoded) and path.is_file():
                with path.open("rb") as handle:
                    handle.seek(size_before)
                    tail = handle.read(landed)
                if tail == encoded[:landed]:
                    if landed < len(encoded):
                        with path.open("ab") as handle:
                            handle.write(encoded[landed:])
                    _write_intent_record(record_path, record, "done")
                    return {"path": display_path, "bytes": len(encoded),
                            "size": path.stat().st_size,
                            "deduplicated": True}
            # The file changed some other way since the interrupted
            # append: append and say so, rather than guess.
            with path.open("ab") as handle:
                handle.write(encoded)
            _write_intent_record(record_path, record, "done")
            return {"path": display_path, "bytes": len(encoded),
                    "size": path.stat().st_size,
                    "note": "The file changed since an interrupted "
                            "append, so this text was appended again; "
                            "check the file for a duplicate."}
    record = {"path": rel, "state": "pending",
              "size_before": path.stat().st_size if path.is_file() else 0,
              "content_sha256": hashlib.sha256(encoded).hexdigest()}
    _write_intent_record(record_path, record, "pending")
    with path.open("ab") as handle:
        handle.write(encoded)
    _write_intent_record(record_path, record, "done")
    return {"path": display_path, "bytes": len(encoded),
            "size": path.stat().st_size}


def _write_intent_record(record_path: Any, record: dict,
                         state: str) -> None:
    record = {**record, "state": state}
    tmp_path = record_path.with_name(
        f".{record_path.name}.tmp-{uuid.uuid4().hex[:8]}")
    tmp_path.write_text(json.dumps(record), encoding="utf-8")
    tmp_path.replace(record_path)


class _StopRequested(Exception):
    """A pause/cancel landed while a step (or its retry backoff) ran."""

    def __init__(self, action: str):
        super().__init__(action)
        self.action = action


async def _await_or_stop(coro, *, timeout: float | None, stop_probe):
    """Await ``coro`` under a timeout, interruptible by pause/cancel.

    Replaces ``asyncio.wait_for`` in the engine (P12-AUTO-AGENT): the
    step runs as a task polled every ``STOP_POLL_SECONDS``; a stop
    request cancels the task and waits for it to actually settle (no
    orphan side effects running on behind the checkpoint), then
    raises ``_StopRequested``. If the step completed cleanly in the
    same instant the stop landed, its real result wins and the stop
    is honoured at the next node boundary instead — discarding a
    finished step would re-run it on resume for nothing. A timeout
    cancels and settles the same way, then raises ``TimeoutError``
    (the old ``wait_for`` contract). Outer cancellation cancels the
    step task too, so nothing is left running behind.
    """
    import time as _time

    task = asyncio.ensure_future(coro)
    deadline = (_time.monotonic() + timeout) if timeout else None
    try:
        while True:
            if task.done():
                return task.result()
            slice_seconds = STOP_POLL_SECONDS if stop_probe else None
            if deadline is not None:
                remaining = deadline - _time.monotonic()
                if remaining <= 0:
                    task.cancel()
                    await asyncio.wait({task})
                    if task.done() and not task.cancelled() \
                            and task.exception() is None:
                        return task.result()
                    raise TimeoutError
                slice_seconds = (remaining if slice_seconds is None
                                 else min(slice_seconds, remaining))
            await asyncio.wait({task}, timeout=slice_seconds)
            if task.done():
                return task.result()
            if stop_probe is not None:
                try:
                    action = stop_probe()
                except Exception:  # noqa: BLE001 — a probe bug never kills a run
                    action = None
                if action in ("pause", "cancel"):
                    task.cancel()
                    await asyncio.wait({task})
                    if not task.cancelled() and task.exception() is None:
                        return task.result()
                    raise _StopRequested(action)
    except BaseException:
        if not task.done():
            task.cancel()
        raise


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
        elif status in ("failed", "failed_continued", "failed_branched"):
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
        raise WorkflowError(
            "This calculation uses a name that has no value. "
            "Check the names in it and try again.")
    if isinstance(tree, _ast.BinOp):
        left, right = _eval_expr(tree.left, variables), _eval_expr(tree.right, variables)
        if isinstance(tree.op, _ast.Add):
            if isinstance(left, (str, bytes, list, tuple)) and isinstance(right, type(left)):
                if len(left) + len(right) > MAX_REPEAT_RESULT:
                    raise WorkflowError(
                        "This calculation would make text longer than "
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
                        "This calculation would repeat text to longer than "
                        f"{MAX_REPEAT_RESULT:,} characters/elements")
            return left * right
        if isinstance(tree.op, _ast.Div):
            return left / right
        if isinstance(tree.op, _ast.Mod):
            # P20-AUTO-AGENT: "%100000000d" % 1 allocated the padding
            # before any cap saw it (the calculator route accepts a
            # 200-char expression). Bound format width/precision and
            # the result, like concatenation/repetition above.
            if isinstance(left, (str, bytes)):
                for width in re.findall(
                        rb"%[-+ #0]*(?:\d+)?(?:\.(\d+))?|"
                        rb"%[-+ #0]*(\d+)",
                        left if isinstance(left, bytes)
                        else left.encode()):
                    digits = width[0] or width[1]
                    if digits and (len(digits) > 9
                                   or int(digits) > MAX_REPEAT_RESULT):
                        raise WorkflowError(
                            "This calculation would pad text wider than "
                            f"{MAX_REPEAT_RESULT:,} characters")
                star_widths = right if isinstance(right, tuple) else (right,)
                if b"*" in (left if isinstance(left, bytes)
                            else left.encode()) and any(
                        isinstance(v, int) and abs(v) > MAX_REPEAT_RESULT
                        for v in star_widths):
                    raise WorkflowError(
                        "This calculation would pad text wider than "
                        f"{MAX_REPEAT_RESULT:,} characters")
                result = left % right
                if len(result) > MAX_REPEAT_RESULT:
                    raise WorkflowError(
                        "This calculation would make text longer than "
                        f"{MAX_REPEAT_RESULT:,} characters")
                return result
            return left % right
        if isinstance(tree.op, _ast.FloorDiv):
            return left // right
        raise WorkflowError(
            "This calculation uses a sign Sangam does not allow "
            "here. Use adding, taking away, multiplying, or "
            "dividing.")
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
        raise WorkflowError(
            "This calculation compares in a way Sangam does not "
            "allow here.")
    if isinstance(tree, _ast.BoolOp):
        # P20-AUTO-AGENT: Python short-circuit semantics — the old
        # eager evaluation raised on "False and missing" and returned
        # a bool where the operand value belongs ("x and y").
        result = None
        for value_node in tree.values:
            result = _eval_expr(value_node, variables)
            if isinstance(tree.op, _ast.And) and not result:
                return result
            if isinstance(tree.op, _ast.Or) and result:
                return result
        return result
    if isinstance(tree, _ast.IfExp):
        return _eval_expr(tree.body, variables) if _eval_expr(tree.test, variables) else _eval_expr(tree.orelse, variables)
    if isinstance(tree, ( _ast.List, _ast.Tuple)):
        return [_eval_expr(e, variables) for e in tree.elts]
    if isinstance(tree, _ast.Dict):
        # P23-AUTO-AGENT: {**x, 'b': 2} silently dropped x - the
        # unpacking key is None in the AST and was filtered out.
        merged: dict = {}
        for key_node, value_node in zip(tree.keys, tree.values,
                                       strict=True):
            if key_node is None:
                unpacked = _eval_expr(value_node, variables)
                if not isinstance(unpacked, dict):
                    raise WorkflowError(
                        "This calculation tries to spread a value that is "
                        "not a set of named values.")
                merged.update(unpacked)
            else:
                merged[_eval_expr(key_node, variables)] = \
                    _eval_expr(value_node, variables)
        return merged
    if isinstance(tree, _ast.Subscript):
        return _eval_expr(tree.value, variables)[_eval_expr(tree.slice, variables)]
    if isinstance(tree, _ast.Call) and isinstance(tree.func, _ast.Name) and tree.func.id in SAFE_BUILTINS:
        # P23-AUTO-AGENT: keyword arguments were silently dropped -
        # sorted(xs, reverse=True) returned ascending, a wrong
        # result presented as success. Honour them; a bad keyword
        # raises TypeError, wrapped as WorkflowError by the caller.
        kwargs = {}
        for keyword in tree.keywords:
            if keyword.arg is None:
                raise WorkflowError(
                    "This calculation passes extra values in a way "
                    "Sangam does not allow here.")
            kwargs[keyword.arg] = _eval_expr(keyword.value, variables)
        return SAFE_BUILTINS[tree.func.id](
            *[_eval_expr(a, variables) for a in tree.args], **kwargs)
    raise WorkflowError(
        "This calculation is written in a way Sangam does not "
        "allow here. Keep it to values, names, and simple sums.")


def eval_code_expression(expression: str, variables: dict) -> Any:
    """Evaluate a restricted expression. Raises WorkflowError on anything else."""
    try:
        tree = _ast.parse(expression, mode="eval")
    except (SyntaxError, ValueError, RecursionError) as exc:
        raise WorkflowError(
            "This calculation could not be read. Check it and "
            "try again.") from exc
    try:
        result = _eval_expr(tree, variables)
    except WorkflowError:
        raise
    except (ArithmeticError, TypeError, KeyError, IndexError,
            ValueError, RecursionError) as exc:
        # P20-AUTO-AGENT: division by zero / missing key / unhashable
        # dict key escaped as raw exceptions; the contract is
        # WorkflowError on anything the expression cannot do.
        raise WorkflowError(
            "This calculation could not be worked out. "
            "Check the values it uses and try again.") from exc
    # P23-AUTO-AGENT: bytes/complex/non-finite results cannot be
    # stored in run history as JSON — the run crashed at finalize
    # instead of the step failing honestly with a plain reason.
    try:
        json.dumps(result, allow_nan=False)
    except (TypeError, ValueError, RecursionError) as exc:
        raise WorkflowError(
            "This calculation gave a result Sangam cannot "
            "keep. Use text, numbers, lists, or named values.") from exc
    return result


def _coerce_scalar(value: Any) -> Any:
    """'7' -> 7, 'true' -> True, JSON text -> parsed; else unchanged."""
    if not isinstance(value, str):
        return value
    text = value.strip()
    if text.lower() in ("true", "false"):
        return text.lower() == "true"
    try:
        return int(text)
    except ValueError:
        pass
    try:
        number = float(text)
    except ValueError:
        pass
    else:
        # P20-AUTO-AGENT: "nan"/"inf"/"1e999" (and a 5000-digit int
        # overflowing float) coerced to non-finite numbers that then
        # compared silently in conditions/filters. They stay text.
        if number == number and number not in (float("inf"), float("-inf")):
            return number
        return value
    if text[:1] in "[{":
        try:
            return json.loads(text)
        except (ValueError, RecursionError):
            pass
    return value


def _render_value(value: Any, run_input: dict, node_outputs: dict) -> Any:
    if isinstance(value, str):
        return _coerce_scalar(render_template(value, run_input, node_outputs))
    if isinstance(value, dict):
        return {k: _render_value(v, run_input, node_outputs)
                for k, v in value.items()}
    if isinstance(value, list):
        return [_render_value(v, run_input, node_outputs) for v in value]
    return value


# Windows reserved device names: a file step writing "con.txt" or
# "notes/NUL" succeeds on Linux but fails (or talks to a device) on
# Windows, so the same flow breaks by OS.
_WINDOWS_RESERVED_NAMES = frozenset(
    {"con", "prn", "aux", "nul", "conin$", "conout$", "clock$"}
    | {f"com{i}" for i in range(0, 10)}
    | {f"lpt{i}" for i in range(0, 10)}
    # P28-AUTO-AGENT: Windows also reserves the superscript forms
    # (COM\u00b9 etc.) and the console device names above.
    | {f"com{c}" for c in "\u00b9\u00b2\u00b3"}
    | {f"lpt{c}" for c in "\u00b9\u00b2\u00b3"})


def _workspace_path(raw: str, *, for_write: bool = False):
    """Resolve a step's file path inside the workspace — never outside.

    P24-AUTO-AGENT Windows traps: a backslash is a folder separator
    on Windows but a literal filename character elsewhere, so
    ``notes\\today.txt`` (what an AI draft commonly emits) wrote a
    subfolder on one OS and a backslash-named file on the other —
    backslashes are separators on every OS here. A write whose name
    Windows would mangle or refuse (reserved device names, trailing
    dots/spaces it silently strips, ``:`` alternate-data-stream
    syntax, other invalid filename characters) is refused plainly
    instead of succeeding on one OS and corrupting on another.
    Reads stay permissive: an existing oddly-named file is readable.
    """
    from pathlib import Path

    from .config import settings

    normalised = str(raw).replace("\\", "/")
    if for_write and len(normalised) > 260:
        # P31-AUTO-AGENT: Windows' classic 260-character path limit
        # includes the workspace root, so a relative path longer
        # than that by itself works on Linux and fails on Windows.
        # Refuse plainly like the other name traps.
        raise WorkflowError(
            "That file name is too long for Windows to store. "
            "Use shorter folder and file names so the flow "
            "works on every computer.")
    if for_write:
        if normalised.strip() in ("", ".", "./"):
            # P27-AUTO-AGENT: a template that rendered empty (or
            # ".") targeted the workspace folder itself and crashed
            # with a raw OS error naming an absolute server path.
            raise WorkflowError(
                "This file step has no file name. Give it a "
                "file inside your Sangam workspace folder.")
        for part in normalised.split("/"):
            if part in ("", ".", ".."):
                continue
            stem = part.split(".", 1)[0].strip().lower()
            # P28-AUTO-AGENT: "name .txt" — Windows strips the
            # space before the dot and stores a different name than
            # the flow wrote. A multibyte part can be under 255
            # characters yet over the 255-byte filesystem limit,
            # which crashed raw on Linux instead of refusing
            # plainly like the other traps.
            if (stem in _WINDOWS_RESERVED_NAMES
                    or part != part.rstrip(". ")
                    or " ." in part
                    or len(part) > 255
                    or len(part.encode("utf-8")) > 255
                    or any(ord(ch) < 32 or ord(ch) == 127
                           for ch in part)
                    or any(ch in part for ch in '<>:"|?*')):
                raise WorkflowError(
                    "That file name cannot be stored on Windows "
                    "as written. Rename it with ordinary letters "
                    "and numbers so the flow works on every "
                    "computer.")
    root = Path(settings.WORKSPACE_ROOT).resolve()
    target = (root / normalised).resolve()
    if target != root and root not in target.parents:
        raise WorkflowError(
            "File steps stay inside your Sangam workspace "
            "folder. Choose a file in there.")
    # FIX13-SEC: the workspace root defaults to the Sangam install
    # folder, so a file step could read .env / key files into a run
    # record (and onward to an http step) or write .git/hooks —
    # the read_file tool and the code workspace already refuse
    # secret-like names; file steps did not. Refuse secret-like
    # basenames (examples allowed, the read_file precedent) and
    # anything under a .git directory, for reads and writes alike.
    # Checked on the resolved target so a symlink with an innocent
    # name pointing at a secret file is refused too.
    from .code_workspace import is_secret_name
    from .permission_policy import is_secret_file_path

    relative = target.relative_to(root)
    name = target.name.lower()
    if ".git" in relative.parts or is_secret_file_path(relative.as_posix()) or (
            not name.endswith((".example", ".sample", ".template"))
            and is_secret_name(target.name)):
        raise WorkflowError(
            "File steps cannot read or write private files "
            "like keys and passwords. Choose an ordinary "
            "file instead.")
    return target


async def _integration_secret(db: Any, user_id: str | None,
                              integration_id: Any) -> str:
    """Credential reuse (P9-AUTO): a step may name a saved integration;
    its encrypted secret is used as the bearer token and never appears
    in the definition, the run record, or any response."""
    if not integration_id:
        return ""
    if db is None or not user_id:
        raise WorkflowError(
            "This step uses a saved connection, so it needs "
            "you signed in to run.")
    from .automation_integrations import AutomationIntegration

    row = await db.get(AutomationIntegration, str(integration_id))
    if row is None or row.user_id != user_id:
        raise WorkflowError(
            "The saved connection this step uses could not be "
            "found. It may have been deleted — choose another "
            "connection in the step.")
    try:
        return row.get_secret()
    except Exception as exc:  # noqa: BLE001 — never leak the value
        raise WorkflowError(
            "The saved connection this step uses could not be "
            "opened. Save it again in Automations, then run "
            "the flow again.") from exc


def _source_items(config: dict, run_input: dict,
                  node_outputs: dict) -> list:
    """The list a data step works on: config.source path, config.items,
    or the previous step's items/list output."""
    if config.get("source"):
        raw = _lookup(str(config["source"]),
                      {"nodes": node_outputs, "input": run_input})
    elif "items" in config:
        raw = _render_value(config.get("items"), run_input, node_outputs)
    elif node_outputs:
        raw = list(node_outputs.values())[-1]
    else:
        raw = run_input.get("items", [])
    if isinstance(raw, dict) and isinstance(raw.get("items"), list):
        raw = raw["items"]
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except (ValueError, RecursionError):
            raw = [part.strip() for part in raw.split(",") if part.strip()]
    return raw if isinstance(raw, list) else [raw]


def _field_of(item: Any, field: str | None) -> Any:
    if not field:
        return item
    return _lookup(field, item) if isinstance(item, dict) else ""


def _compare_values(left: Any, op: str, right: Any) -> bool:
    left, right = _coerce_scalar(left), _coerce_scalar(right)
    if op == "==":
        return left == right or str(left) == str(right)
    if op == "!=":
        return not _compare_values(left, "==", right)
    if op == "contains":
        return str(right) in str(left)
    if op == "not_contains":
        return str(right) not in str(left)
    if op == "starts_with":
        return str(left).startswith(str(right))
    if op == "ends_with":
        return str(left).endswith(str(right))
    if op == "is_empty":
        return left in ("", None, [], {})
    if op == "is_not_empty":
        return left not in ("", None, [], {})
    try:
        return {">": left > right, "<": left < right,
                ">=": left >= right, "<=": left <= right}[op]
    except TypeError:
        return {">": str(left) > str(right), "<": str(left) < str(right),
                ">=": str(left) >= str(right),
                "<=": str(left) <= str(right)}[op]


MAX_SUBWORKFLOW_DEPTH = 3


async def _run_node(
    node: dict, run_input: dict, node_outputs: dict, db: Any = None,
    user_id: str | None = None, subworkflow_chain: tuple = (),
) -> Any:
    """Execute one node (no retries/timeout here — the caller wraps).

    ``db`` is required by the llm/agent/tool nodes (provider keys, team
    runs); it is threaded through from run_workflow_row. Direct
    execute_definition callers without a db get a clear error from
    those node types instead of a silent failure.
    """
    ntype = node["type"]
    config = node.get("config") or {}
    if ntype == "workflow":
        # P13-AUTO-AGENT sub-workflow reuse: run one of the owner's
        # other saved workflows as this step, so a shared flow lives
        # in one place instead of copy-pasted subgraphs drifting.
        # Owner-scoped by id (another account's workflow is "not
        # found"), a disabled child stays off, cycles are refused by
        # name, and nesting is depth-capped. The child runs through
        # this same engine; its outputs + per-step statuses come back
        # as this step's output ({{nodes.<step>.outputs.<child step>}}).
        # A child that needs human input fails this step honestly —
        # pausing the parent checkpoint across a child would re-run
        # the child's earlier side effects on resume.
        if db is None or not user_id:
            raise WorkflowError(
                "This step runs another workflow, so it needs "
                "you signed in to run.")
        child_id = str(config.get("workflow_id") or "").strip()
        if child_id in subworkflow_chain:
            raise WorkflowError(
                "This workflow would run itself in a cycle, "
                "so it was stopped. Remove the step that "
                "loops back.")
        if len(subworkflow_chain) > MAX_SUBWORKFLOW_DEPTH:
            raise WorkflowError(
                "Workflows inside workflows can go at most "
                f"{MAX_SUBWORKFLOW_DEPTH} levels deep, so this "
                "step was stopped.")
        from sqlalchemy import select

        from .models import Workflow

        child = (await db.execute(select(Workflow).where(
            Workflow.id == child_id,
            Workflow.user_id == user_id))).scalars().first()
        if child is None:
            raise WorkflowError(
                "The workflow this step should run could not "
                "be found. It may have been deleted — choose "
                "another workflow in the step.")
        if not child.enabled:
            raise WorkflowError(
                f"'{child.name}' is switched off, so it did "
                "not run. Switch it on first if this step "
                "should run it.")
        child_definition = loads_or(child.definition_json, None)
        if not isinstance(child_definition, dict):
            raise WorkflowError(
                f"'{child.name}' could not be read, so it "
                "cannot run. Open it in the builder and save "
                "it again.")
        mapping = config.get("input")
        if isinstance(mapping, dict):
            child_input = {
                key: (render_template(value, run_input, node_outputs)
                      if isinstance(value, str) else value)
                for key, value in mapping.items()}
        else:
            child_input = dict(run_input or {})
        # P15-AUTO-AGENT: the child's intent scope derives from this
        # step, so a parent retry/resume re-derives the child's same
        # intent keys and its internal saves are not duplicated.
        _scope = _INTENT_SCOPE.get()
        # P28-AUTO-AGENT: a sub-workflow step bypassed the child's
        # daily cap and left no run row at all — invisible spend.
        # Claim a child run row atomically under the child's cap
        # (invalid stored cap fails closed) and finalise it like
        # any run, so history shows what ran and the cap counts it.
        child_name = child.name
        from .models import WorkflowRun as _ChildRun  # noqa: PLC0415

        _cap = daily_cap_from_definition(child_definition, child_name)
        child_run = _ChildRun(
            id=f"wfr-{uuid.uuid4().hex[:12]}",
            workflow_id=child_id, user_id=user_id, status="running",
            input_json=_json.dumps(child_input, default=str),
            started_at=datetime.now(UTC))
        claimed = await claim_workflow_run(db, child_run, _cap)
        if claimed is None:
            raise await _daily_cap_refusal(
                db, child_id, child_name, _cap)
        child_run = claimed
        await _record_workflow_event(
            db, child_run, "run.started",
            f"Workflow {child_name} started as a step of another flow")
        await db.commit()
        try:
            outputs, results, error = await execute_definition(
                child_definition, child_input, db=db, user_id=user_id,
                intent_scope=(f"{_scope}:{node['id']}"
                              if _scope else None),
                _subworkflow_chain=(*subworkflow_chain, child_id),
                # SB-02: the child's own persisted arming ack
                # authorizes its send steps, never the parent's.
                effect_ack_hash=getattr(child, "effect_ack_hash", None))
        except Exception as exc:
            _finalize_run(child_run, {}, {}, str(exc))
            await _record_workflow_event(
                db, child_run, "run.failed", str(exc))
            await db.commit()
            raise
        _finalize_run(child_run, outputs, results, error)
        await _record_workflow_event(
            db, child_run, f"run.{child_run.status}",
            child_run.error or "")
        await db.commit()
        if error:
            if _control_error_kind(error, results) == "awaiting_input":
                raise WorkflowError(
                    f"'{child_name}' needs a person to answer "
                    "before it can finish, so it cannot run "
                    "inside another flow. Run it directly "
                    "instead.")
            raise WorkflowError(
                f"'{child_name}' did not finish: {error}")
        return {"workflow": child_name, "workflow_id": child_id,
                "run_id": child_run.id,
                "outputs": outputs,
                "steps": {nid: r.get("status")
                          for nid, r in results.items()
                          if isinstance(r, dict)}}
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
            last = list(node_outputs.values())[-1]
            if isinstance(last, dict):
                # A Start step hands over {kind, input}; a data step
                # hands over named fields. Pick the human text field
                # instead of stringifying the whole object.
                inner = last.get("input") if isinstance(last.get("input"), dict) else {}
                text = str(last.get("text") or last.get("message")
                           or inner.get("text") or run_input.get("text", "")
                           or "")
            else:
                text = str(last or "")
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
        raise WorkflowError(
            "This text step can make text upper case, lower "
            "case, reversed, trimmed, or title case. Choose "
            "one of those in the step.")
    if ntype == "retrieve":

        from .rag import retrieve_hybrid_chunks
        from .rag_visibility import rag_visible_file_ids

        query = render_template(config.get("query", ""), run_input, node_outputs)
        file_ids = config.get("file_ids") or []
        if not file_ids:
            return []
        if db is None:
            raise WorkflowError(
                "This step searches your files, so it needs "
                "you signed in to run.")
        # Stale-pointers decision (SG-0094/SG-0147, 2026-12-04): a
        # file id in a workflow definition that no longer exists is
        # left in the definition, not stripped on file delete —
        # rag_visible_file_ids selects by SQL existence, so dangling
        # ids silently drop out here and the run degrades to fewer
        # (or no) chunks instead of crashing or serving stale
        # content. Rewriting every definition on file delete would
        # mutate user-authored JSON for no user-visible gain.
        visible_ids = await rag_visible_file_ids(db, user_id, file_ids)
        # FIX26-B: hybrid retrieval inline froze chat streaming for
        # the whole embedding/Chroma/tokenize pass.
        chunks = await asyncio.to_thread(
            retrieve_hybrid_chunks, query, visible_ids,
            top_k=int(config.get("top_k", 5))) if visible_ids else []
        return [c.get("citation", {}) for c in chunks]
    if ntype == "memory_save":
        from .memory import MemoryKind, save_memory

        content = render_template(config.get("content", ""), run_input, node_outputs)
        if not content.strip():
            # P27-AUTO-AGENT: an empty rendered content recorded
            # {"memory_id": None} as a succeeded step.
            raise WorkflowError(
                "This memory step has nothing to remember, "
                "so nothing was saved.")
        kind = config.get("kind", "semantic")
        if kind not in ("episodic", "semantic", "procedural"):
            raise WorkflowError(
                "This memory step saves a kind of memory "
                "Sangam does not know. Choose one from the "
                "list in the step.")
        key = _intent_key(node, {"user_id": user_id or "",
                                 "content": content, "kind": kind})
        # SAFE-0 Batch 2: a workflow-saved memory is derived
        # data — pending owner review, never "manual"/live, so an
        # AI-planted flow cannot steer future chats silently.
        record = await save_memory(
            content, kind=MemoryKind(kind), user_id=user_id or "",
            origin="auto", status="pending", defense_scan=True,
            record_id=key[:12] if key else None)
        if record is None:
            raise WorkflowError(
                "This memory could not be saved. Try running "
                "the flow again.")
        return {"memory_id": record.id}
    if ntype == "http_fetch":

        from .config import http_fetch_timeout
        from .ingest_url import (
            charset_from_content_type,
            decode_body,
            html_to_text,
        )

        url = render_template(config.get("url", ""), run_input, node_outputs).strip()
        # FIX33-D: get_capped resolves+pins once (off-loop) and
        # raises the same IngestUrlError; no separate blocking
        # validate_url pass first.
        from .ingest_url import MAX_BODY_BYTES, BodyTooLarge, get_capped

        try:
            status, headers, body = await get_capped(
                url, max_bytes=MAX_BODY_BYTES,
                headers={"User-Agent": "Sangam/1.0 (+local-first)"})
        except BodyTooLarge:
            raise WorkflowError(
                "That page is too large for this step to "
                "read (over 2 MB).") from None
        if status != 200:
            raise WorkflowError(
                "That page could not be read (the site "
                f"answered {status}). Check the address in "
                "the step.")
        decoded = decode_body(
            body, charset_from_content_type(
                headers.get("content-type") or ""))
        return html_to_text(decoded)[:4000]
    if ntype == "web_extract":
        # P17-EXTRACT: structured page read for later steps. The
        # extractor owns SSRF pinning, robots, caps and honest
        # paywall/JS errors; Markdown is capped so run history stays
        # bounded, with the truncation stated.
        from .web_extract import ExtractError, extract_url

        url = render_template(config.get("url", ""), run_input, node_outputs).strip()
        try:
            result = await extract_url(url)
        except ExtractError as exc:
            raise WorkflowError(str(exc)) from exc
        if len(result["markdown"]) > 20000:
            result = {**result, "markdown": result["markdown"][:20000],
                      "truncated": True}
        # P18-EXTRACT: tables now carry records + CSV too; bound the
        # run-history payload the same way Markdown is bounded.
        result = {**result,
                  "tables": [{**t, "rows": t["rows"][:20],
                              "records": t["records"][:20],
                              "csv": t["csv"][:4000]}
                             for t in result["tables"][:5]],
                  "entries": result["entries"][:50]}
        return result
    if ntype == "llm":
        prompt = render_template(config.get("prompt", ""), run_input, node_outputs)
        if not prompt.strip():
            # P27-AUTO-AGENT: a template that rendered empty still
            # called (and paid) the model with no question.
            raise WorkflowError(
                "This model step has no prompt, so the model "
                "was not called.")
        if db is None:
            raise WorkflowError(
                "This model step needs you signed in, so "
                "your saved model connection can be used.")
        from .llm import default_model_id, stream_completion

        system = render_template(config.get("system", ""), run_input, node_outputs)
        model = config.get("model") or await default_model_id(db, user_id=user_id)
        if not model:
            raise WorkflowError(
                "No model is connected yet, so this step "
                "could not run. Connect a model (or a free "
                "local one) in Settings.")
        messages = ([{"role": "system", "content": system}] if system else []) + [{"role": "user", "content": prompt}]
        temperature = config.get("temperature", 0.7)
        if not isinstance(temperature, (int, float)) \
                or isinstance(temperature, bool) \
                or not math.isfinite(float(temperature)):
            raise WorkflowError(
                "This model step's creativity setting is "
                "not a usable number, so the model was "
                "not called.")
        parts: list[str] = []
        async for chunk in stream_completion(model, messages, db,
                                             temperature=float(temperature),
                                             user_id=user_id):
            parts.append(chunk if isinstance(chunk, str) else (getattr(chunk, "text", None) or ""))
        text = "".join(parts)
        if config.get("output_format") == "json":
            # Structured output (P9-AUTO): parse, optionally check the
            # named fields are present; a non-JSON reply fails the step
            # honestly instead of passing prose downstream as data.
            cleaned = text.strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip()
            try:
                parsed = json.loads(cleaned)
            except ValueError as exc:
                raise WorkflowError(
                    "The model did not give the structured "
                    "answer this step asked for. Try running "
                    "the flow again.") from exc
            fields = config.get("output_fields") or []
            if fields and not isinstance(parsed, dict):
                raise WorkflowError(
                    "The model's structured answer was in the "
                    "wrong shape for this step. Try running "
                    "the flow again.")
            if fields and isinstance(parsed, dict):
                missing = [f for f in fields if f not in parsed]
                if missing:
                    raise WorkflowError(
                        "The model's structured answer left "
                        "out some of what this step asked for. "
                        "Try running the flow again.")
            return parsed
        if not text.strip():
            # P26-AUTO-AGENT: an empty reply is not a result —
            # recording it "succeeded" fed "" downstream and hid a
            # provider/model failure from retries and history.
            raise WorkflowError(
                "The model gave an empty reply for this "
                "step. Try running the flow again.")
        return text
    if ntype == "agent":
        task = render_template(config.get("task", ""), run_input, node_outputs)
        if not task.strip():
            raise WorkflowError(
                "This agent step has no task, so no team "
                "was run.")
        if db is None:
            raise WorkflowError(
                "This agent step needs you signed in to run.")
        from .llm import default_model_id
        from .teams.runner import run_team

        model = config.get("model") or await default_model_id(db, user_id=user_id)
        result = await run_team(config["team"], task, model, db, user_id=user_id)
        output = result.output if hasattr(result, "output") else str(result)
        if not str(output or "").strip():
            # P26-AUTO-AGENT: empty team output is a failure, not a
            # succeeded step handing "" downstream.
            raise WorkflowError(
                "The agent team gave an empty answer for "
                "this step. Try running the flow again.")
        return {"team": config["team"], "output": output}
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
        elif op == "not_contains":
            value = str(right) not in str(left)
        elif op == "starts_with":
            value = str(left).startswith(str(right))
        elif op == "ends_with":
            value = str(left).endswith(str(right))
        elif op == "is_empty":
            value = not str(left).strip()
        elif op == "is_not_empty":
            value = bool(str(left).strip())
        else:
            try:
                value = {"<": left_v < right_v, ">": left_v > right_v,
                         "<=": left_v <= right_v, ">=": left_v >= right_v}[op]
            except TypeError as exc:
                raise WorkflowError(
                    "These two things cannot be compared in "
                    "that way. Check the comparison in the "
                    "step.") from exc
        return {"branch": "true" if value else "false", "value": value}
    if ntype == "loop":
        raw_items = render_template(config.get("items", ""), run_input, node_outputs)
        try:
            items = json.loads(raw_items)
        except (ValueError, TypeError):
            items = [p.strip() for p in raw_items.split(",") if p.strip()]
        if not isinstance(items, list):
            items = [items]
        max_items = int(config.get("max_items", 2_000_000))
        if len(items) > max_items:
            raise WorkflowError(
                f"This loop has {len(items)} items, more "
                f"than the {max_items} it allows. Raise the "
                "limit in the step or split the list first.")
        out = []
        output_chars = 0
        for i, item in enumerate(items):
            rendered = render_template(
                config["item_template"], run_input, node_outputs,
                extra={"item": item, "item_index": i})
            output_chars += len(rendered)
            if output_chars > MAX_LOOP_OUTPUT_CHARS:
                raise WorkflowError(
                    "This loop would make too much text (over "
                    f"{MAX_LOOP_OUTPUT_CHARS:,} characters). "
                    "Split the list or shorten what each item "
                    "makes.")
            out.append(rendered)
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
        from urllib.parse import urljoin, urlparse

        from .config import http_fetch_timeout
        from .ingest_url import html_to_text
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
        while queue and len(pages) < max_pages:
            url, depth = queue.pop(0)
            if url in seen:
                continue
            seen.add(url)
            try:
                from .ingest_url import (
                    MAX_BODY_BYTES,
                    pinned_stream,
                    read_capped,
                    resolve_url_async,
                )

                async with pinned_stream(
                        await resolve_url_async(url), "GET",
                        headers={"User-Agent": "Sangam/1.0 (+local-first)"},
                        timeout=http_fetch_timeout()) as resp:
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
        if not pages:
            # P27-AUTO-AGENT: every page failing (unreachable,
            # non-200) returned [] as a succeeded step, so
            # downstream read "the site has no pages" for "the
            # crawl never happened".
            raise WorkflowError(
                "This crawl step could not read any page "
                "from that address. Check the address in "
                "the step.")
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
            # P13-STRESS: bounded user regex — a catastrophic pattern
            # fails honestly instead of hanging the event loop.
            from .resource_limits import UserRegexError, user_regex_find_all  # noqa: PLC0415

            try:
                matches = await asyncio.to_thread(
                    user_regex_find_all, str(config["pattern"]), text)
            except UserRegexError as exc:
                raise WorkflowError(
                    "The pattern this step uses to pull text "
                    "out could not be used. Check the pattern "
                    "in the step.") from exc
            return matches if config.get("mode", "all") == "all" else (matches[0] if matches else {})
        path = config["json_path"]
        try:
            data = json.loads(text)
        except (ValueError, TypeError) as exc:
            raise WorkflowError(
                "What this step was given is not structured "
                "data it can pull from. Check the step "
                "before it.") from exc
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
            raise WorkflowError(
                f"Step '{node['id']}' could not finish: "
                f"{result.error}")
        if result.result is None:
            raise WorkflowError(
                f"Step '{node['id']}' gave no result. Try "
                "running the flow again.")
        return _coerce_skill_output(
            node["id"], result.result, config.get("output_type", "string"))
    # --- P9-AUTO builder library ---
    if ntype == "trigger":
        # The Start step: passes the run input through, tagged with how
        # the flow was started, so later steps can read {{nodes.start}}.
        return {"kind": config.get("kind", "manual"), "input": run_input}
    if ntype == "set_data":
        return {key: _render_value(value, run_input, node_outputs)
                for key, value in (config.get("fields") or {}).items()}
    if ntype == "switch":
        value = _render_value(config.get("value"), run_input, node_outputs)
        for case in config.get("cases") or []:
            if _coerce_scalar(case.get("equals")) == value \
                    or str(case.get("equals")) == str(value):
                return {"branch": case["label"], "value": value}
        return {"branch": config.get("default", "default"), "value": value}
    if ntype == "merge":
        # Everything wired into this step, by step id. (Upstream ids are
        # the outputs present so far; the canvas wires the intent.)
        wanted = config.get("from") if isinstance(config.get("from"), list) else None
        return {nid: out for nid, out in node_outputs.items()
                if wanted is None or nid in wanted}
    if ntype == "split":
        if config.get("source"):
            raw = _lookup(str(config["source"]),
                          {"nodes": node_outputs, "input": run_input})
        else:
            raw = _render_value(config.get("items"), run_input, node_outputs)
        if isinstance(raw, str):
            try:
                raw = json.loads(raw)
            except ValueError:
                raw = [p.strip() for p in raw.split(",") if p.strip()]
        items = raw if isinstance(raw, list) else [raw]
        return {"items": items, "count": len(items)}
    if ntype == "wait":
        until_raw = config.get("until")
        if until_raw is not None and str(until_raw).strip():
            until_text = render_template(
                str(until_raw), run_input, node_outputs).strip()
            until = _parse_wait_until(until_text)
            if until is None:
                raise WorkflowError(
                    "This wait step's time could not be read. "
                    "Write it like 2030-01-01 09:00.")
            seconds = (until - datetime.now(UTC)).total_seconds()
            if seconds > MAX_WAIT_SECONDS:
                raise WorkflowError(
                    "That wait is too long for a wait step "
                    f"(at most {MAX_WAIT_SECONDS} seconds). "
                    "Use a schedule to start the flow later "
                    "instead.")
            seconds = max(0.0, seconds)
            if seconds:
                await asyncio.sleep(seconds)
            return {"waited_seconds": round(seconds, 3),
                    "until": until_text}
        seconds = float(config.get("seconds", 0))
        if seconds:
            await asyncio.sleep(seconds)
        return {"waited_seconds": seconds}
    if ntype == "http_request":
        from .ingest_url import MAX_BODY_BYTES, pinned_stream, read_capped, resolve_url_async

        url = render_template(config.get("url", ""), run_input, node_outputs).strip()
        target = await resolve_url_async(url)  # SSRF guard + pin, same as fetch/crawl
        headers = {str(k): render_template(str(v), run_input, node_outputs)
                   for k, v in (config.get("headers") or {}).items()}
        secret = await _integration_secret(db, user_id, config.get("integration_id"))
        if secret and not any(k.lower() == "authorization" for k in headers):
            headers["Authorization"] = f"Bearer {secret}"
        body = config.get("body")
        content = (render_template(str(body), run_input, node_outputs)
                   if body is not None else None)
        if content and not any(k.lower() == "content-type" for k in headers):
            headers["Content-Type"] = "application/json"
        # P15-AUTO-AGENT: a stable Idempotency-Key on every attempt of
        # a mutating request, so a server that honours the header can
        # dedupe a retry whose first attempt already landed. The
        # author's own header always wins; safe methods need none.
        method = str(config.get("method", "GET")).upper()
        if method != "GET" and not any(
                k.lower() == "idempotency-key" for k in headers):
            key = _intent_key(node, {"user_id": user_id or "",
                                     "method": method, "url": url,
                                     "body": content})
            if key:
                headers["Idempotency-Key"] = key
        async with pinned_stream(
                target, config.get("method", "GET"), headers=headers,
                content=content, timeout=30) as resp:
            raw = await read_capped(resp, MAX_BODY_BYTES)
            status = resp.status_code
        text = raw.decode("utf-8", errors="replace")
        try:
            parsed: Any = json.loads(text)
        except ValueError:
            parsed = None
        if status >= 400 and config.get("fail_on_error", True):
            raise WorkflowError(
                "That web address refused the request (it "
                f"answered {status}). Check the address in "
                "the step.")
        return {"status": status, "json": parsed, "text": text[:4000]}
    if ntype == "notify":
        channel = config.get("channel", "inbox")
        title = render_template(config.get("title", "Sangam automation"),
                                run_input, node_outputs)
        message = render_template(config.get("message", ""),
                                  run_input, node_outputs)
        if not title.strip() and not message.strip():
            raise WorkflowError(
                "This message step has no title or message, "
                "so nothing was sent.")
        if channel == "inbox":
            if db is None or not user_id:
                raise WorkflowError(
                    "This message step needs you signed in "
                    "to run.")
            from .models import Notification
            from .notifications import record_notification

            # P15-AUTO-AGENT: the inbox dedup key is the step's
            # intent key, not a fresh random id per attempt — a
            # retry/resume records the same notification once.
            key = _intent_key(node, {"user_id": user_id,
                                     "title": title, "message": message})
            dedup_key = (f"wf-notify:{key[:48]}" if key
                         else f"wf-notify:{uuid.uuid4().hex}")
            existing = (await db.execute(_sa_select(Notification).where(
                Notification.dedup_key == dedup_key))).scalars().first()
            row = await record_notification(
                db, user_id=user_id, dedup_key=dedup_key,
                kind="workflow_notify", title=title[:200], body=message,
                source_type="workflow", source_id=node["id"])
            await db.commit()
            if row is None:
                # P26-AUTO-AGENT: no notification row landed — that
                # is a failed delivery, not a succeeded step with
                # delivered: False buried in its output.
                raise WorkflowError(
                    "That message could not be saved to your "
                    "inbox. Try running the flow again.")
            out = {"channel": "inbox", "delivered": True,
                   "title": title}
            if existing is not None:
                out["deduplicated"] = True
            return out
        if channel == "gotify":
            if db is None or not user_id:
                raise WorkflowError(
                    "This message step needs you signed in "
                    "to run.")
            from .gotify import deliver_event

            attempt = await deliver_event(
                db, user_id=user_id, event_type="workflow_completed",
                title=title, body=message)
            await db.commit()
            if attempt is None:
                raise WorkflowError(
                    "Push messages are not set up or are "
                    "switched off for your account, so "
                    "nothing was sent.")
            if attempt.get("status") != "sent":
                # P26-AUTO-AGENT: a failed push attempt returned as a
                # succeeded step, so retries never fired and history
                # claimed the notification went out.
                raise WorkflowError(
                    "That push message could not be sent. "
                    "Check push messages in Settings, then "
                    "run the flow again.")
            return {"channel": "gotify", "status": attempt.get("status"),
                    "title": title}
        # ntfy / generic webhook: user-supplied URL, SSRF-guarded + pinned.
        from .ingest_url import MAX_BODY_BYTES, pinned_request, resolve_url_async

        url = render_template(config.get("url", ""), run_input, node_outputs).strip()
        target = await resolve_url_async(url)
        secret = await _integration_secret(db, user_id, config.get("integration_id"))
        headers = {"Title": title[:200]}
        if secret:
            headers["Authorization"] = f"Bearer {secret}"
        payload = (message if channel == "ntfy"
                   else json.dumps({"title": title, "message": message}))
        if channel == "webhook":
            headers["Content-Type"] = "application/json"
        key = _intent_key(node, {"user_id": user_id or "",
                                 "channel": channel, "url": url,
                                 "title": title, "message": message})
        if key:
            headers["Idempotency-Key"] = key
        resp = await pinned_request(
            target, "POST", headers=headers, content=payload,
            timeout=15, max_bytes=MAX_BODY_BYTES)
        if resp.status_code >= 400:
            raise WorkflowError(
                "That message address refused the message "
                f"(it answered {resp.status_code}). Check "
                "the address in the step.")
        return {"channel": channel, "status": resp.status_code, "title": title}
    if ntype == "calendar_create":
        if not render_template(config["title"], run_input,
                               node_outputs).strip() \
                or not render_template(str(config["starts_at"]),
                                       run_input, node_outputs).strip():
            raise WorkflowError(
                "This calendar step has no title or start "
                "time, so no event was created.")
        if db is None or not user_id:
            raise WorkflowError(
                "This calendar step needs you signed in to run.")
        from .calendar_events import CalendarEvent, normalise_event_payload

        payload = {
            "title": render_template(config["title"], run_input, node_outputs),
            "starts_at": render_template(str(config["starts_at"]),
                                         run_input, node_outputs),
            "description": render_template(config.get("description", ""),
                                           run_input, node_outputs),
            "location": render_template(config.get("location", ""),
                                        run_input, node_outputs),
            "timezone": config.get("timezone", "UTC"),
        }
        if config.get("ends_at"):
            payload["ends_at"] = render_template(
                str(config["ends_at"]), run_input, node_outputs)
        try:
            fields = normalise_event_payload(payload)
        except ValueError as exc:
            raise WorkflowError(
                "This calendar step's event could not be "
                "read. Check the title, time and time zone "
                "in the step.") from exc
        # P15-AUTO-AGENT: the intent key rides the existing
        # (user_id, external_uid) unique constraint — a retry/resume
        # finds the event it already created instead of adding one.
        key = _intent_key(node, {"user_id": user_id, "payload": payload})
        if key:
            existing = (await db.execute(_sa_select(CalendarEvent).where(
                CalendarEvent.user_id == user_id,
                CalendarEvent.external_uid == f"sangam-wf:{key[:40]}",
            ))).scalars().first()
            if existing is not None:
                return {"id": existing.id, "title": existing.title,
                        "starts_at": existing.starts_at.isoformat(),
                        "deduplicated": True}
            event = CalendarEvent(
                id=key[:12], user_id=user_id, source="automation",
                external_uid=f"sangam-wf:{key[:40]}", **fields)
            event, deduplicated = await _existing_or_commit(
                db, event, CalendarEvent, event.id, user_id)
        else:
            event = CalendarEvent(user_id=user_id, source="automation",
                                  **fields)
            db.add(event)
            await db.commit()
            await db.refresh(event)
            deduplicated = False
        out = {"id": event.id, "title": event.title,
               "starts_at": event.starts_at.isoformat()}
        if deduplicated:
            out["deduplicated"] = True
        return out
    if ntype == "note_create":
        if not render_template(config.get("title", ""), run_input,
                               node_outputs).strip() \
                and not render_template(config.get("body", ""),
                                        run_input, node_outputs).strip():
            raise WorkflowError(
                "This note step has no title or text, so no "
                "note was created.")
        if db is None or not user_id:
            raise WorkflowError(
                "This note step needs you signed in to run.")
        from .quick_notes import QuickNote, note_out, validate_note

        title, body = validate_note(
            render_template(config.get("title", ""), run_input, node_outputs),
            render_template(config.get("body", ""), run_input, node_outputs))
        # P15-AUTO-AGENT: deterministic id from the intent key, so a
        # retry/resume recognises the note it already saved.
        key = _intent_key(node, {"user_id": user_id, "title": title,
                                 "body": body})
        deduplicated = False
        if key:
            note = await db.get(QuickNote, key[:12])
            if note is not None and note.user_id == user_id:
                deduplicated = True
            else:
                note, deduplicated = await _existing_or_commit(
                    db, QuickNote(id=key[:12], user_id=user_id,
                                  title=title, body=body),
                    QuickNote, key[:12], user_id)
        else:
            note = QuickNote(user_id=user_id, title=title, body=body)
            db.add(note)
            await db.commit()
            await db.refresh(note)
        out = note_out(note)
        result = {"id": out["id"], "title": out["title"]}
        if deduplicated:
            result["deduplicated"] = True
        return result
    if ntype == "email":
        to = render_template(str(config["to"]), run_input, node_outputs)
        if not [a for a in to.split(",") if a.strip()] \
                or not render_template(config["subject"], run_input,
                                       node_outputs).strip():
            # P27-AUTO-AGENT: a rendered-empty recipient/subject
            # saved a draft addressed to nobody as success.
            raise WorkflowError(
                "This email step has no one to send to or "
                "no subject, so no draft was created.")
        if db is None or not user_id:
            raise WorkflowError(
                "This email step needs you signed in to run.")
        mode = config.get("mode", "draft")
        draft, deduplicated, account = await _draft_for_intent(
            db, node, user_id,
            [a.strip() for a in to.split(",") if a.strip()],
            render_template(config["subject"], run_input,
                            node_outputs)[:500],
            render_template(config.get("body", ""), run_input,
                            node_outputs),
            mode)
        if mode == "send":
            # confirm_send was validated at save time: this send IS the
            # user's own automation instruction, never a model decision.
            if draft.status == "sent":
                # P15-AUTO-AGENT: an earlier attempt already sent
                # this exact intent; never send it twice.
                return {"id": draft.id, "status": "sent",
                        "deduplicated": True}
            if account is None:
                raise WorkflowError(
                    "No email account is set up, so this "
                    "draft cannot be sent. Set one up in "
                    "Settings, or keep the step as a draft.")
            from .email_inbox import send_draft

            sent = await send_draft(db, account, draft)
            return {"id": draft.id, "status": sent.get("status", "sent")}
        out = {"id": draft.id, "status": "draft"}
        if deduplicated:
            out["deduplicated"] = True
        return out
    if ntype == "diagram":
        from .diagrams import lint_mermaid

        source = render_template(config["source"], run_input, node_outputs)
        issues = lint_mermaid(source)
        return {"ok": not any(i.get("level") == "error" for i in issues),
                "source": source, "issues": issues}
    if ntype == "file_read":
        path = _workspace_path(
            render_template(config["path"], run_input, node_outputs))
        if not path.is_file():
            raise WorkflowError(
                "That file could not be found in your "
                "Sangam workspace folder. Check the file "
                "name in the step.")
        # P13-STRESS: read only the cap (+1 to report truncation) —
        # read_bytes()[:cap] loaded a huge file whole first.
        # FIX10-PERF: off the event loop (a workflow run must not
        # stall chat streaming).
        def _read_capped() -> bytes:
            with path.open("rb") as handle:
                return handle.read(262_145)

        raw = await asyncio.to_thread(_read_capped)
        # P24-AUTO-AGENT: UTF-16/BOM files (Windows defaults) decode
        # as written, not as UTF-8 mojibake.
        from .automations import decode_workspace_text

        return {"path": config["path"],
                "content": decode_workspace_text(raw[:262_144]),
                "truncated": len(raw) > 262_144}
    if ntype == "file_write":
        path = _workspace_path(
            render_template(config["path"], run_input, node_outputs),
            for_write=True)
        content = render_template(config.get("content", ""),
                                  run_input, node_outputs)
        encoded = content.encode("utf-8")

        # FIX10-PERF: dedupe compare + atomic write off the event
        # loop. The compare reads the existing file whole when its
        # size matches the new content — with a multi-MB template
        # that was a multi-MB read + write on the loop per run.
        def _write_deduped() -> bool:
            path.parent.mkdir(parents=True, exist_ok=True)
            # P15-AUTO-AGENT: writing the same bytes again is
            # recognised as the same intent and skipped (mtime and
            # all) instead of rewriting on every retry/resume.
            if path.is_file() and path.stat().st_size == len(encoded):
                # FIX38-D: streamed compare — read_bytes() held a
                # second whole copy of a multi-MB file beside
                # ``encoded`` just to dedupe it.
                offset = 0
                with path.open("rb") as handle:
                    while chunk := handle.read(65_536):
                        if chunk != encoded[offset:offset + len(chunk)]:
                            break
                        offset += len(chunk)
                    else:
                        if offset == len(encoded):
                            return True
            # P13-STRESS: atomic replace — a disk-full/crash
            # mid-write must not truncate the previous file.
            tmp_path = path.with_name(
                f".{path.name}.tmp-{uuid.uuid4().hex[:8]}")
            try:
                # P24-AUTO-AGENT: binary write — text mode on
                # Windows translates \n to \r\n, so the bytes on
                # disk never matched the dedupe comparison or the
                # reported count.
                tmp_path.write_bytes(encoded)
                os.replace(tmp_path, path)
            except BaseException:
                tmp_path.unlink(missing_ok=True)
                raise
            return False

        deduplicated = await asyncio.to_thread(_write_deduped)
        if deduplicated:
            return {"path": config["path"], "bytes": len(encoded),
                    "deduplicated": True}
        return {"path": config["path"], "bytes": len(encoded)}
    if ntype == "knowledge_search":
        # Search your own saved knowledge/memory; no files chosen means
        # memory recall, chosen files mean cited retrieval (retrieve).
        query = render_template(config["query"], run_input, node_outputs)
        if not query.strip():
            raise WorkflowError(
                "This search step has nothing to search "
                "for, so nothing was searched.")
        if config.get("file_ids"):
            if db is None:
                raise WorkflowError(
                    "This search step needs you signed in "
                    "to run.")
            from .rag import retrieve_hybrid_chunks
            from .rag_visibility import rag_visible_file_ids

            visible = await rag_visible_file_ids(db, user_id, config["file_ids"])
            chunks = (await asyncio.to_thread(
                retrieve_hybrid_chunks,
                query, visible, top_k=int(config.get("top_k", 5)))
                if visible else [])
            return [c.get("citation", {}) for c in chunks]
        from .memory import recall

        hits = await recall(query, user_id=user_id or "",
                            top_k=int(config.get("top_k", 5)))
        from .memory.trust import memory_provenance

        return [{"content": getattr(h, "content", str(h)),
                 **memory_provenance(h)} for h in hits]
    if ntype == "image_generate":
        prompt = render_template(config["prompt"], run_input, node_outputs)
        if not prompt.strip():
            raise WorkflowError(
                "This image step has no description, so no "
                "image was made.")
        try:
            from .image_gen.service import generate_images

            images = await asyncio.to_thread(
                generate_images, prompt, owner_id=user_id)
        except Exception as exc:  # noqa: BLE001 — honest unavailable
            raise WorkflowError(
                "Images cannot be made just now. Check the "
                "image settings, then run the flow again.") from exc
        if not images:
            raise WorkflowError(
                "No image was made for this step. Try "
                "running the flow again.")
        return {"images": [getattr(i, "id", str(i)) for i in images],
                "prompt": prompt}
    if ntype == "voice_speak":
        text = render_template(config["text"], run_input, node_outputs)
        if not text.strip():
            raise WorkflowError(
                "This voice step has no words, so nothing "
                "was spoken.")
        try:
            from .voice_engine import LocalSpeechEngine

            engine = LocalSpeechEngine()
            audio, mime = await asyncio.to_thread(
                engine.synthesize, text, config.get("voice") or None)
        except Exception as exc:  # noqa: BLE001 — honest unavailable
            raise WorkflowError(
                "Voice cannot be made just now. Check the "
                "voice settings, then run the flow again.") from exc
        if not audio:
            raise WorkflowError(
                "No voice was made for this step. Try "
                "running the flow again.")
        return {"mime": mime, "bytes": len(audio), "text": text[:200]}
    # --- P10-AUTO depth steps ---
    if ntype == "data_transform":
        items = _source_items(config, run_input, node_outputs)
        if len(items) > 100_000:
            raise WorkflowError(
                "This list step works on at most 100,000 "
                "items. Filter or split the list first.")
        op = config["op"]
        field = str(config.get("field") or "") or None
        if op == "aggregate":
            fn = config.get("fn", "count")
            numbers = []
            for item in items:
                value = _coerce_scalar(_field_of(item, field))
                if isinstance(value, (int, float)) \
                        and not isinstance(value, bool):
                    numbers.append(value)
            if fn == "count":
                value = len(items)
            elif not numbers:
                value = 0 if fn == "sum" else None
            elif fn == "sum":
                value = sum(numbers)
            elif fn == "avg":
                value = sum(numbers) / len(numbers)
            elif fn == "min":
                value = min(numbers)
            else:
                value = max(numbers)
            return {"value": value, "count": len(items), "fn": fn}
        if op == "filter":
            wanted = _render_value(config.get("value"), run_input,
                                   node_outputs)
            items = [item for item in items if _compare_values(
                _field_of(item, field), config.get("compare", "=="), wanted)]
        elif op == "sort":
            def _sort_key(item: Any) -> tuple:
                value = _coerce_scalar(_field_of(item, field))
                if isinstance(value, (int, float)) \
                        and not isinstance(value, bool):
                    return (0, float(value), "")
                return (1, 0.0, str(value))
            items = sorted(items, key=_sort_key,
                           reverse=bool(config.get("reverse")))
        elif op == "dedupe":
            seen_keys: set[str] = set()
            unique = []
            for item in items:
                key = json.dumps(_field_of(item, field), sort_keys=True,
                                 default=str)
                if key not in seen_keys:
                    seen_keys.add(key)
                    unique.append(item)
            items = unique
        elif op == "pick":
            fields = [str(f) for f in config.get("fields") or []]
            items = [{f: _field_of(item, f) for f in fields}
                     if isinstance(item, dict) else item
                     for item in items]
        elif op == "pluck":
            items = [_field_of(item, field) for item in items]
        elif op == "limit":
            items = items[:int(config.get("limit", 10))]
        elif op == "reverse":
            items = list(reversed(items))
        return {"items": items, "count": len(items)}
    if ntype == "date_time":
        from datetime import timedelta

        op = config.get("op", "now")
        raw = render_template(str(config.get("value") or ""),
                              run_input, node_outputs).strip()
        if op == "now" or not raw:
            moment = datetime.now(UTC)
        else:
            try:
                moment = datetime.fromisoformat(
                    raw.replace("Z", "+00:00"))
            except ValueError as exc:
                raise WorkflowError(
                    "This date step's date could not be "
                    "read. Write it like 2030-01-01 09:00.") from exc
            if moment.tzinfo is None:
                moment = moment.replace(tzinfo=UTC)
        if op == "add":
            moment = moment + timedelta(
                days=float(config.get("days", 0)),
                hours=float(config.get("hours", 0)),
                minutes=float(config.get("minutes", 0)))
        fmt = str(config.get("format") or "%Y-%m-%d %H:%M")
        return {"iso": moment.astimezone(UTC).isoformat(),
                "date": moment.date().isoformat(),
                "time": moment.strftime("%H:%M"),
                "formatted": moment.strftime(fmt)}
    if ntype == "file_list":
        from pathlib import Path

        from .config import settings as _settings

        root = Path(_settings.WORKSPACE_ROOT).resolve()
        rendered_folder = render_template(
            str(config["path"]), run_input, node_outputs) \
            if config.get("path") is not None else "."
        if not rendered_folder.strip():
            # P27-AUTO-AGENT: an empty rendered path resolved to
            # the workspace root and listed everything as success.
            # An absent path still means the root, as before.
            raise WorkflowError(
                "This file-list step has no folder. Give "
                "it a folder inside your Sangam workspace.")
        folder = _workspace_path(rendered_folder)
        pattern = str(config.get("pattern") or "*")
        recursive = bool(config.get("recursive"))
        limit = int(config.get("limit", 100))

        # FIX13-PERF: the scan (glob + resolve + stat per entry, up
        # to the 50k cap) ran on the event loop, freezing chat
        # streaming for its whole duration on a big workspace tree.
        def _scan() -> dict:
            if not folder.is_dir():
                raise WorkflowError(
                    "That folder could not be found in your "
                    "Sangam workspace. Check the folder name "
                    "in the step.")
            found = (folder.rglob(pattern) if recursive
                     else folder.glob(pattern))
            files = []
            scanned = 0
            truncated = False
            for path in found:
                scanned += 1
                if scanned > 50_000:
                    truncated = True  # huge tree: stop, say so honestly
                    break
                resolved = path.resolve()
                if not path.is_file() or (
                        resolved != root and root not in resolved.parents):
                    continue  # never list through a link out
                if ".sangam-intents" in resolved.relative_to(root).parts:
                    continue  # P15 append-intent ledger, not a user file
                files.append(resolved.relative_to(root).as_posix())
            # P26-AUTO-AGENT: sort before applying the limit and say
            # so when it cuts — before, an arbitrary filesystem-order
            # subset came back with truncated: False.
            files.sort()
            if len(files) > limit:
                truncated = True
                files = files[:limit]
            return {"files": files, "count": len(files),
                    "truncated": truncated}

        return await asyncio.to_thread(_scan)
    if ntype == "file_append":
        rendered_path = render_template(config["path"], run_input,
                                        node_outputs)
        path = _workspace_path(rendered_path, for_write=True)
        content = render_template(config.get("content", ""),
                                  run_input, node_outputs)
        path.parent.mkdir(parents=True, exist_ok=True)
        key = _intent_key(node, {"user_id": user_id or "",
                                 "path": rendered_path,
                                 "content": content})
        return _append_once(path, content, key, config["path"])
    if ntype == "calendar_list":
        if db is None or not user_id:
            raise WorkflowError(
                "This calendar step needs you signed in to run.")
        from datetime import timedelta

        from sqlalchemy import select as _select

        from .calendar_events import CalendarEvent

        now = datetime.now(UTC).replace(tzinfo=None)
        horizon = now + timedelta(days=int(config.get("days_ahead", 7)))
        rows = (await db.execute(
            _select(CalendarEvent).where(
                CalendarEvent.user_id == user_id,
                CalendarEvent.starts_at >= now.replace(
                    hour=0, minute=0, second=0, microsecond=0),
                CalendarEvent.starts_at <= horizon)
            .order_by(CalendarEvent.starts_at)
            .limit(int(config.get("limit", 20))))).scalars().all()
        events = [{"id": r.id, "title": r.title,
                   "starts_at": r.starts_at.isoformat(),
                   "ends_at": r.ends_at.isoformat() if r.ends_at else None,
                   "location": r.location or ""} for r in rows]
        return {"events": events, "count": len(events)}
    if ntype == "note_search":
        if db is None or not user_id:
            raise WorkflowError(
                "This note step needs you signed in to run.")
        from sqlalchemy import desc as _desc
        from sqlalchemy import or_ as _or
        from sqlalchemy import select as _select

        from .quick_notes import QuickNote

        query = render_template(str(config.get("query") or ""),
                                run_input, node_outputs).strip()
        stmt = _select(QuickNote).where(QuickNote.user_id == user_id)
        if query:
            pattern = "%" + query.replace("\\", "\\\\") \
                .replace("%", "\\%").replace("_", "\\_") + "%"
            stmt = stmt.where(_or(
                QuickNote.title.ilike(pattern, escape="\\"),
                QuickNote.body.ilike(pattern, escape="\\")))
        rows = (await db.execute(
            stmt.order_by(_desc(QuickNote.updated_at))
            .limit(int(config.get("limit", 20))))).scalars().all()
        notes = [{"id": r.id, "title": r.title,
                  "body": (r.body or "")[:500],
                  "pinned": bool(r.pinned)} for r in rows]
        return {"notes": notes, "count": len(notes)}
    if ntype == "email_list":
        if db is None or not user_id:
            raise WorkflowError(
                "This email step needs you signed in to run.")
        from sqlalchemy import or_ as _or
        from sqlalchemy import select as _select

        from .email_inbox import EmailMessageRow

        stmt = _select(EmailMessageRow).where(
            EmailMessageRow.user_id == user_id)
        if config.get("unread_only"):
            stmt = stmt.where(EmailMessageRow.seen.is_(False))
        query = render_template(str(config.get("query") or ""),
                                run_input, node_outputs).strip()
        if query:
            pattern = "%" + query.replace("\\", "\\\\") \
                .replace("%", "\\%").replace("_", "\\_") + "%"
            stmt = stmt.where(_or(
                EmailMessageRow.subject.ilike(pattern, escape="\\"),
                EmailMessageRow.sender.ilike(pattern, escape="\\")))
        rows = (await db.execute(
            stmt.order_by(EmailMessageRow.date_at.desc().nulls_last())
            .limit(int(config.get("limit", 20))))).scalars().all()
        # Subjects/senders/snippets only — bodies stay in the inbox
        # surface; a flow that needs one asks the human.
        emails = [{"id": r.id, "subject": r.subject, "sender": r.sender,
                   "snippet": r.snippet, "seen": bool(r.seen),
                   "date_at": r.date_at.isoformat() if r.date_at else None}
                  for r in rows]
        return {"emails": emails, "count": len(emails)}
    if ntype == "email_draft":
        # Draft only, by construction: there is no send path in this
        # step at all. The human reviews and sends from the inbox.
        to = render_template(str(config["to"]), run_input, node_outputs)
        if not [a for a in to.split(",") if a.strip()] \
                or not render_template(config["subject"], run_input,
                                       node_outputs).strip():
            raise WorkflowError(
                "This email step has no one to send to or "
                "no subject, so no draft was created.")
        if db is None or not user_id:
            raise WorkflowError(
                "This email step needs you signed in to run.")
        draft, deduplicated, _account = await _draft_for_intent(
            db, node, user_id,
            [a.strip() for a in to.split(",") if a.strip()],
            render_template(config["subject"], run_input,
                            node_outputs)[:500],
            render_template(config.get("body", ""), run_input,
                            node_outputs),
            "draft")
        out = {"id": draft.id, "status": "draft", "sent": False,
               "note": "Draft saved — review and send it yourself."}
        if deduplicated:
            out["deduplicated"] = True
        return out
    if ntype == "task_create":
        title = render_template(config["title"], run_input,
                                node_outputs)[:200]
        if not title.strip():
            raise WorkflowError(
                "This task step has no title, so no task "
                "was created.")
        if db is None or not user_id:
            raise WorkflowError(
                "This task step needs you signed in to run.")
        from .goal_models import Task

        description = render_template(config.get("description", ""),
                                      run_input, node_outputs)
        priority = config.get("priority", "medium")
        key = _intent_key(node, {"user_id": user_id, "title": title,
                                 "description": description,
                                 "priority": priority})
        deduplicated = False
        if key:
            task = await db.get(Task, f"task-{key[:12]}")
            if task is not None and task.user_id == user_id:
                deduplicated = True
            else:
                task, deduplicated = await _existing_or_commit(
                    db, Task(id=f"task-{key[:12]}", user_id=user_id,
                             title=title, description=description,
                             status="todo", priority=priority),
                    Task, f"task-{key[:12]}", user_id)
        else:
            task = Task(
                id=f"task-{uuid.uuid4().hex[:12]}", user_id=user_id,
                title=title, description=description,
                status="todo", priority=priority)
            db.add(task)
            await db.commit()
            await db.refresh(task)
        out = {"id": task.id, "title": task.title,
               "status": task.status, "priority": task.priority}
        if deduplicated:
            out["deduplicated"] = True
        return out
    if ntype == "task_list":
        if db is None or not user_id:
            raise WorkflowError(
                "This task step needs you signed in to run.")
        from sqlalchemy import desc as _desc
        from sqlalchemy import select as _select

        from .goal_models import TASK_STATUSES, Task

        stmt = _select(Task).where(Task.user_id == user_id)
        status = str(config.get("status") or "").strip()
        if status:
            if status not in TASK_STATUSES:
                raise WorkflowError(
                    "This task step asks for tasks in a "
                    "state Sangam does not know. Choose a "
                    "state from the list in the step.")
            stmt = stmt.where(Task.status == status)
        rows = (await db.execute(
            stmt.order_by(_desc(Task.updated_at))
            .limit(int(config.get("limit", 20))))).scalars().all()
        tasks = [{"id": r.id, "title": r.title, "status": r.status,
                  "priority": r.priority} for r in rows]
        return {"tasks": tasks, "count": len(tasks)}
    raise WorkflowError(
        "This step is a kind Sangam does not know. "
        "Replace it with a step from the list.")



def node_fingerprint(node: dict) -> str:
    """Stable hash of a node's executable identity (P3-76, D-P3-76-3):
    type + config + run_if. Partial re-execution compares these."""
    material = json.dumps(
        {"type": node.get("type"), "config": node.get("config") or {},
         "run_if": node.get("run_if")},
        sort_keys=True, default=str)
    return hashlib.sha256(material.encode("utf-8")).hexdigest()[:16]


def _stale_checkpoint_nodes(definition: dict, order: list[str],
                            resume_results: dict | None) -> tuple[set, set]:
    """Checkpoint nodes that must NOT be reused on resume (P14-AUTO-AGENT).

    Returns (changed, stale): ``changed`` are checkpoint nodes whose
    recorded fingerprint no longer matches the step as now written —
    the user edited the step after the checkpoint, so reusing its old
    output would pass off a result the current step never produced.
    ``stale`` adds everything downstream of a changed node (wires +
    template refs): those steps consumed the old output, so their
    checkpoint results are stale even though their own config is
    untouched. A checkpoint entry with no fingerprint (pre-fingerprint
    runs, older branched failures) cannot prove a change and keeps
    the long-standing reuse behaviour — never a surprise re-run of a
    step that may have applied a side effect.
    """
    by_id = {n["id"]: n for n in definition["nodes"]}
    checkpoint = resume_results or {}
    changed = {
        nid for nid in order
        if isinstance(checkpoint.get(nid), dict)
        and checkpoint[nid].get("status") in (
            "succeeded", "failed_branched", "failed_continued")
        and checkpoint[nid].get("fingerprint")
        and checkpoint[nid]["fingerprint"] != node_fingerprint(by_id[nid])
    }
    if not changed:
        return changed, set()
    upstream = _upstream_map(definition, order)
    stale = set(changed)
    grew = True
    while grew:
        grew = False
        for nid in order:
            if nid not in stale and upstream[nid] & stale:
                stale.add(nid)
                grew = True
    return changed, stale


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
    # P17-AUTO-AGENT: corrupt stored history (non-object top level or
    # entries) degrades to "nothing reusable", like
    # plan_rerun_from_step — it used to crash the rerun endpoints.
    if not isinstance(old_results, dict):
        old_results = {}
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
        old = old_results.get(nid)
        if not isinstance(old, dict):
            old = {}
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


def _upstream_map(definition: dict, order: list[str]) -> dict[str, set[str]]:
    """Dependencies per node: wires plus ``{{nodes.x}}`` template refs."""
    by_id = {n["id"]: n for n in definition["nodes"]}
    upstream: dict[str, set[str]] = {nid: set() for nid in order}
    for edge in definition.get("edges") or []:
        if isinstance(edge, dict) and edge.get("from") in upstream \
                and edge.get("to") in upstream:
            upstream[edge["to"]].add(edge["from"])
    for nid, node in by_id.items():
        text = str(node.get("config") or {}) + str(node.get("run_if") or "")
        for ref in re.findall(r"nodes\.([A-Za-z0-9_-]+)", text):
            if ref in upstream and ref != nid:
                upstream[nid].add(ref)
    return upstream


def plan_rerun_from_step(definition: dict, old_results: dict,
                         from_node: str) -> dict:
    """Re-run from one step (P10-AUTO): that step and everything
    downstream of it (wires + template refs) run again; steps that
    succeeded before and are not downstream are reused from the
    checkpoint. A step that never succeeded cannot be reused, so it
    re-runs too — the plan says exactly what will happen."""
    definition = _expanded(definition)
    order = validate_definition(definition)
    if from_node not in order:
        raise WorkflowError(
            "There is no step with that name in this "
            "workflow. Choose a step that is in it.")
    upstream = _upstream_map(definition, order)
    if not isinstance(old_results, dict):
        old_results = {}  # corrupt stored history: re-run, never crash
    rerun: list[str] = []
    reuse: list[str] = []
    rerun_set: set[str] = set()
    for nid in order:
        old = old_results.get(nid)
        if not isinstance(old, dict):
            old = {}
        must = (nid == from_node
                or bool(upstream[nid] & rerun_set)
                or old.get("status") != "succeeded")
        if must:
            rerun.append(nid)
            rerun_set.add(nid)
        else:
            reuse.append(nid)
    return {"from_node": from_node, "rerun": rerun, "reuse": reuse}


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

async def execute_definition(  # noqa: PLR0913 — engine options, keyword-only
    definition: dict,
    run_input: dict,
    *,
    on_node_done=None,
    db: Any = None,
    user_id: str | None = None,
    resume_outputs: dict | None = None,
    resume_results: dict | None = None,
    should_stop=None,
    stop_probe=None,
    intent_scope: str | None = None,
    _subworkflow_chain: tuple = (),
    effect_ack_hash: str | None = None,
) -> tuple[dict, dict, str | None]:
    """Execute a definition under one logical-run intent scope.

    SB-02: send steps (email-send, external notify, mutating or
    secret-bearing HTTP, sub-workflow) fire only under
    ``effect_ack_hash`` bound to the exact current send effects —
    the persisted arming ack for saved workflows, or the owner's
    explicit ack for an attended playground/test run. Missing or
    stale ack refuses the whole run before any node executes, so
    an unattended (scheduled/event/webhook) send can never fire
    without valid approval. Fail closed for direct callers too.

    ``intent_scope`` (P15-AUTO-AGENT) identifies the logical run for
    step intent keys: retries inside this execution and a later
    resume of the same run (which inherits the scope) derive the
    same keys and do not duplicate internal saves. Callers that do
    not name a scope get a fresh ephemeral one per execution, so
    retries still dedupe and separate executions never merge.
    """
    # SB-02 gate, before any node runs. Checkpoint-reused and
    # pinned send steps do not fire in this execution, so they do
    # not block a resume; every send step that would actually run
    # needs the ack bound to the exact current effects.
    from .effect_kernel import workflow_send_effects as _send_effects

    _expanded_def = _expanded(definition) \
        if isinstance(definition, dict) else definition
    _effects = _send_effects(_expanded_def)
    if _effects:
        _done = {nid for nid, r in (resume_results or {}).items()
                 if isinstance(r, dict)
                 and r.get("status") in ("succeeded",
                                         "failed_branched",
                                         "failed_continued")}
        _pinned = {n.get("id") for n in
                   (_expanded_def.get("nodes") or [])
                   if isinstance(n, dict) and "pinned_output" in n} \
            if isinstance(_expanded_def, dict) else set()
        _live = [e for e in _effects
                 if e["node"] not in _done and e["node"] not in _pinned]
        if _live:
            _refusal = send_gate_refusal(definition, effect_ack_hash)
            if _refusal is not None:
                raise WorkflowError(_refusal)
    token = _INTENT_SCOPE.set(intent_scope or f"run-{uuid.uuid4().hex}")
    try:
        return await _execute_definition(
            definition, run_input, on_node_done=on_node_done, db=db,
            user_id=user_id, resume_outputs=resume_outputs,
            resume_results=resume_results, should_stop=should_stop,
            stop_probe=stop_probe, _subworkflow_chain=_subworkflow_chain)
    finally:
        _INTENT_SCOPE.reset(token)


async def _execute_definition(
    definition: dict,
    run_input: dict,
    *,
    on_node_done=None,
    db: Any = None,
    user_id: str | None = None,
    resume_outputs: dict | None = None,
    resume_results: dict | None = None,
    should_stop=None,
    stop_probe=None,
    _subworkflow_chain: tuple = (),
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
    ``succeeded`` there are reused without re-executing (D-WF-4),
    unless the step was edited since the checkpoint (fingerprint
    mismatch, P14-AUTO-AGENT) — then it and everything downstream
    re-run, with a plain ``checkpoint_note`` in history;
    every other node is (re-)evaluated, so a failed node re-runs and
    ``run_if`` gates are re-checked against the (possibly patched)
    input. ``should_stop`` is called before each node and returns
    "pause" | "cancel" | None. ``stop_probe`` (P12-AUTO-AGENT) is a
    non-consuming variant polled *while* a node runs (and during its
    retry backoff): a stop interrupts the running node promptly
    instead of waiting for the boundary. Either way the stopped node
    and the remaining nodes are marked ``pending`` (not skipped —
    they have not finished and may run on resume; an interrupted node
    is marked ``interrupted`` with its attempt count and, for steps
    that may already have applied a side effect, a plain note saying
    resume may apply it twice), and ``paused:<node_id>`` /
    ``cancelled:<node_id>`` is returned as the error. ``should_stop``
    stays boundary-only and is never polled, so counting callers
    (playground stepping) keep their exact semantics.
    """
    import inspect as _inspect
    import time as _time

    async def _notify(nid: str, result: dict) -> None:
        if not on_node_done:
            return
        outcome = on_node_done(nid, result)
        if _inspect.isawaitable(outcome):
            await outcome

    definition = _expanded(definition)
    order = validate_definition(definition)
    by_id = {n["id"]: n for n in definition["nodes"]}
    # P9-AUTO: per-step input inspection — each result records the run
    # input plus the outputs wired into it (bounded), so execution
    # history shows exactly what a step saw.
    upstream: dict[str, list[str]] = {nid: [] for nid in by_id}
    # P10-AUTO error branches: an edge may carry on="error"/"success".
    # Only explicitly gated wires gate — a normal wire keeps the
    # long-standing behaviour (the step runs in topo order), so every
    # pre-P10 definition behaves exactly as before.
    gated_in: dict[str, list[tuple[str, str]]] = {nid: [] for nid in by_id}
    error_out: set[str] = set()
    for edge in definition.get("edges") or []:
        if isinstance(edge, dict) and edge.get("to") in upstream \
                and edge.get("from") in by_id:
            upstream[edge["to"]].append(edge["from"])
            if edge.get("on") in EDGE_ON:
                gated_in[edge["to"]].append((edge["from"], edge["on"]))
                if edge["on"] == "error":
                    error_out.add(edge["from"])
    outcomes: dict[str, str] = {}  # nid -> success | error | skipped

    def _timing(started_mono: float, started_iso: str) -> dict:
        return {"started_at": started_iso,
                "finished_at": datetime.now(UTC).isoformat(),
                "duration_ms": round(
                    (_time.monotonic() - started_mono) * 1000, 3)}

    def _input_snapshot(nid: str) -> dict:
        # P11-AUTO-AGENT: history is inspectable, credentials are not.
        # Secret-named values (nested too) and secret-bearing strings
        # are redacted in the snapshot only — execution and downstream
        # outputs keep the real values.
        snap = {"input": _redact_for_history(run_input),
                "nodes": {u: _redact_for_history(node_outputs.get(u))
                          for u in upstream[nid]}}
        if len(json.dumps(snap, default=str)) > 8000:
            # P13-STRESS: this used to keep the full run input while
            # claiming "truncated" — every node's history row then
            # carried the whole (possibly megabyte) input. Keep the
            # keys and a bounded preview instead.
            redacted = _redact_for_history(run_input)
            keys = (sorted(str(k) for k in redacted)[:50]
                    if isinstance(redacted, dict) else [])
            preview = json.dumps(redacted, default=str)[:2000]
            snap = {"input": {"keys": keys, "preview": preview},
                    "nodes": {}, "truncated": True}
        return snap
    # P14-AUTO-AGENT resume-after-edit: a checkpoint node whose step
    # was edited since the checkpoint (fingerprint mismatch), and
    # everything downstream of it, re-runs instead of reusing a stale
    # result; history says so in plain language.
    changed_checkpoint, stale_checkpoint = _stale_checkpoint_nodes(
        definition, order, resume_results)

    def _checkpoint_note(nid: str) -> dict:
        if nid in changed_checkpoint:
            return {"checkpoint_note":
                    "This step changed since the checkpoint, so it ran "
                    "again instead of reusing the old result."}
        if nid in stale_checkpoint:
            return {"checkpoint_note":
                    "An earlier step changed since the checkpoint, so "
                    "this step ran again instead of reusing the old "
                    "result."}
        return {}

    node_outputs: dict[str, Any] = dict(resume_outputs or {})
    # Stale checkpoint outputs are dropped up front: if a changed step
    # is skipped this time (run_if / branch), downstream must see
    # "nothing", never the pre-edit value.
    for _stale_nid in stale_checkpoint:
        node_outputs.pop(_stale_nid, None)
    node_results: dict[str, dict] = {}
    failed = False
    failure_error: str | None = None
    awaiting_node: str | None = None
    stopped: str | None = None
    stop_node: str | None = None
    for nid in order:
        resume_status = (resume_results or {}).get(nid, {}).get("status")
        if resume_status in ("succeeded", "failed_branched",
                             "failed_continued") \
                and nid not in stale_checkpoint:
            # Checkpoint reuse (D-WF-4): never re-execute a node that
            # already succeeded — non-idempotent nodes (llm, agent)
            # must not run twice for one logical run. P11-AUTO-AGENT:
            # a branched/continued failure is likewise a terminal,
            # handled outcome for this logical run (the rescue path
            # already consumed it); re-running it on resume could
            # apply its partial side effects twice. Its outcome stays
            # "error" so error-gated rescue steps still run.
            node_results[nid] = dict(resume_results[nid])
            node_outputs[nid] = (resume_outputs or {}).get(nid)
            outcomes[nid] = "success" if resume_status == "succeeded" \
                else "error"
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
        # P13-AUTO-AGENT: name template refs that resolve to nothing
        # in this step's history record (debugging depth; the step
        # still runs — empty may be intended).
        unresolved = _unresolved_template_refs(node, run_input,
                                               node_outputs)
        unresolved_field = ({"unresolved_refs": unresolved}
                            if unresolved else {})
        # Batch 3: run_if gates a node on a rendered condition (e.g. the
        # output of a condition node: {{nodes.check.branch}} == 'true' is
        # expressed as run_if "{{nodes.check.branch}}" — truthy runs).
        if node.get("run_if") is not None:
            rendered = render_template(str(node["run_if"]), run_input, node_outputs)
            if not _truthy(rendered):
                node_results[nid] = {"status": "skipped", "output": None,
                                     "error": None, "attempts": 0,
                                     "reason": "run_if false",
                                     "input": _input_snapshot(nid),
                                     "duration_ms": 0,
                                     **unresolved_field,
                                     **_checkpoint_note(nid)}
                outcomes[nid] = "skipped"
                await _notify(nid, node_results[nid])
                continue
        if gated_in[nid] and not any(
                outcomes.get(src) == want for src, want in gated_in[nid]):
            wants = "/".join(sorted({want for _src, want in gated_in[nid]}))
            node_results[nid] = {
                "status": "skipped", "output": None, "error": None,
                "attempts": 0, "duration_ms": 0,
                "reason": f"{wants} branch not taken",
                "input": _input_snapshot(nid), **unresolved_field,
                **_checkpoint_note(nid)}
            outcomes[nid] = "skipped"
            await _notify(nid, node_results[nid])
            continue
        if "pinned_output" in node:
            # P9-AUTO pin/mock data: the step does not run; downstream
            # steps see the pinned value. Marked pinned in history so
            # a mock is never mistaken for a real result.
            # P26-AUTO-AGENT: pinned steps obey run_if / branch gating
            # exactly like real steps — before, a gated-off pinned
            # step still fed its mock value downstream as if the
            # branch had been taken.
            node_outputs[nid] = node["pinned_output"]
            _now = datetime.now(UTC).isoformat()
            node_results[nid] = {"status": "succeeded",
                                 "output": node["pinned_output"],
                                 "error": None, "attempts": 0,
                                 "pinned": True,
                                 "input": _input_snapshot(nid),
                                 "started_at": _now, "finished_at": _now,
                                 "duration_ms": 0,
                                 **unresolved_field,
                                 "fingerprint": node_fingerprint(node),
                                 **_checkpoint_note(nid)}
            outcomes[nid] = "success"
            await _notify(nid, node_results[nid])
            continue
        retries = node.get("retries", 0)
        timeout = node.get("timeout_seconds", DEFAULT_TIMEOUT_SECONDS)
        attempts = 0
        last_error: Exception | None = None
        output: Any = None
        attempt_errors: list[str] = []
        retry_delays: list[float] = []
        interrupted_action: str | None = None
        started_mono = _time.monotonic()
        started_iso = datetime.now(UTC).isoformat()
        for attempt in range(retries + 1):
            attempts = attempt + 1
            try:
                seen_outputs = (
                    {u: node_outputs[u] for u in upstream[nid]
                     if u in node_outputs}
                    if node["type"] == "merge" else node_outputs)
                output = await _await_or_stop(
                    _run_node(node, run_input, seen_outputs, db=db,
                              user_id=user_id,
                              **({"subworkflow_chain": _subworkflow_chain}
                                 if node["type"] == "workflow" else {})),
                    timeout=timeout, stop_probe=stop_probe)
                last_error = None
                break
            except _StopRequested as exc:
                # P12-AUTO-AGENT: pause/cancel landed mid-step. Not a
                # failure, never retried, never a phantom success: the
                # step stays pending and re-runs on resume.
                interrupted_action = exc.action
                break
            except HumanInputNeeded as exc:
                # A pause is not a failure and is never retried: record
                # it and stop the run here; resume replays from input.
                node_results[nid] = {"status": "awaiting_input", "output": None,
                                     "error": None, "attempts": attempts,
                                     "prompt": exc.prompt,
                                     **unresolved_field,
                                     **_checkpoint_note(nid)}
                awaiting_node = nid
                failure_error = f"awaiting_input:{nid}"
                break
            except Exception as exc:  # noqa: BLE001 — recorded, then retried/failed
                last_error = exc
                attempt_errors.append(_error_text(
                    exc, node_id=nid, timeout=timeout))
                if attempt < retries:
                    # P10-AUTO exponential backoff: retry_delay_seconds
                    # is the first wait, doubling each retry (capped).
                    # Unset keeps the old short linear pause.
                    base = node.get("retry_delay_seconds")
                    delay = (min(float(base) * (2 ** attempt), 60.0)
                             if base is not None
                             else 0.05 * (attempt + 1))
                    retry_delays.append(delay)
                    if delay:
                        try:
                            # A stop during the backoff ends the step
                            # now — no further attempt is started.
                            await _await_or_stop(
                                asyncio.sleep(delay), timeout=None,
                                stop_probe=stop_probe)
                        except _StopRequested as exc:
                            interrupted_action = exc.action
                            break
        if awaiting_node is not None:
            node_results[nid].update(_timing(started_mono, started_iso))
            outcomes[nid] = "skipped"
            await _notify(nid, node_results[nid])
            continue
        if interrupted_action is not None:
            stopped = interrupted_action
            stop_node = nid
            failure_error = (
                f"{'paused' if stopped == 'pause' else 'cancelled'}:{nid}")
            may_have_applied = node["type"] in MAY_HAVE_APPLIED_NODE_TYPES
            if stopped == "pause":
                note = ("Paused while this step was running. It will "
                        "run again when you resume.")
            else:
                note = ("Cancelled while this step was running. It "
                        "did not finish.")
            if may_have_applied:
                # P15-AUTO-AGENT: internal saves are recognised on
                # resume and not duplicated; only effects Sangam
                # cannot dedupe keep the "may happen twice" warning.
                retry_note = _retry_history_note(node) or ""
                if "does not make a duplicate" in retry_note:
                    note += (" It may already have done something "
                             "(like saving), but Sangam will "
                             "recognise the same save on resume and "
                             "not do it twice."
                             if stopped == "pause" else
                             " It may already have done something "
                             "(like saving).")
                elif "Idempotency-Key" in retry_note:
                    note += (" It may already have reached the other "
                             "side; Sangam sent a stable "
                             "Idempotency-Key so that side can "
                             "recognise a resume.")
                else:
                    note += (" It may already have done something "
                             "(like saving or sending)"
                             + (", so that may happen twice."
                                if stopped == "pause" else "."))
            node_results[nid] = {
                "status": "pending", "output": None, "error": None,
                "attempts": attempts, "interrupted": True,
                "may_have_applied": may_have_applied, "note": note,
                "reason": f"{stopped} during {nid}",
                "input": _input_snapshot(nid),
                "attempt_errors": attempt_errors,
                "retry_delays": retry_delays,
                **unresolved_field, **_checkpoint_note(nid),
                **_timing(started_mono, started_iso)}
            await _notify(nid, node_results[nid])
            continue
        history = {"attempt_errors": attempt_errors,
                   "retry_delays": retry_delays,
                   **_checkpoint_note(nid),
                   **_timing(started_mono, started_iso)}
        if attempts > 1:
            # P14 retry honesty, P15 prevention: history says
            # plainly whether the retry could duplicate, was
            # recognised, or carried an Idempotency-Key.
            retry_note = _retry_history_note(node)
            if retry_note:
                history["note"] = retry_note
        if last_error is not None:
            error_text = _error_text(last_error, node_id=nid,
                                     timeout=timeout)
            outcomes[nid] = "error"
            branched = node.get("on_error") == "branch" or nid in error_out
            if branched or node.get("on_error") == "continue":
                # Continue-on-error (P9) / error branch (P10): record
                # the failure, hand downstream an {error} value, and
                # keep the flow going. Explicit on="error" wiring is
                # itself the instruction to branch, even when the
                # step's own on_error still says stop.
                node_outputs[nid] = {
                    "error": error_text,
                    "branch": "error", "step": nid, "attempts": attempts}
                node_results[nid] = {
                    "status": ("failed_branched" if branched
                               else "failed_continued"),
                    "output": node_outputs[nid],
                    "error": error_text, "attempts": attempts,
                    "input": _input_snapshot(nid), **history,
                    **unresolved_field,
                    # P14-AUTO-AGENT: fingerprint handled failures too,
                    # so resume can tell "same step, handled" from
                    # "step fixed since" (the latter re-runs).
                    "fingerprint": node_fingerprint(node),
                }
            else:
                node_results[nid] = {
                    "status": "failed", "output": None,
                    "error": error_text, "attempts": attempts,
                    "input": _input_snapshot(nid), **history,
                    **unresolved_field,
                    "fingerprint": node_fingerprint(node),
                }
                failed = True
                failure_error = error_text
        else:
            outcomes[nid] = "success"
            node_outputs[nid] = output
            node_results[nid] = {"status": "succeeded", "output": output, "error": None,
                                 "attempts": attempts,
                                 "input": _input_snapshot(nid), **history,
                                 **unresolved_field,
                                 "fingerprint": node_fingerprint(node)}
        await _notify(nid, node_results[nid])
    return node_outputs, node_results, failure_error


async def playground_step(definition: dict, run_input: dict,
                          outputs: dict | None = None,
                          results: dict | None = None,
                          *, steps: int = 1, db: Any = None,
                          user_id: str | None = None,
                          effect_ack_hash: str | None = None) -> dict:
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
        raise WorkflowError(
            "Choose between 1 and 50 steps to run at a "
            "time.")
    expanded = _expanded(definition)
    order = validate_definition(expanded)
    seen = {"count": 0}

    def should_stop() -> str | None:
        seen["count"] += 1
        return "pause" if seen["count"] > steps else None

    new_outputs, new_results, error = await execute_definition(
        expanded, run_input or {}, db=db, user_id=user_id,
        resume_outputs=outputs or {}, resume_results=results or {},
        should_stop=should_stop, effect_ack_hash=effect_ack_hash)
    # A pause at the step boundary is the control working, not an
    # error. P26-AUTO-AGENT: only a real boundary pause (checkpoint
    # evidence) is cleared — a node error that merely starts with
    # "paused:" stays an error and the playground is not "done".
    if _control_error_kind(error, new_results) == "paused":
        error = None
    pending = [nid for nid in order
               if new_results.get(nid, {}).get("status") in (None, "pending")]
    return {"outputs": new_outputs, "node_results": new_results,
            "error": error, "order": order,
            "done": not pending and not error,
            "next_node": pending[0] if pending else None}


# --- P9-AUTO: test one step, AI drafting, event triggers -----------------

async def test_single_node(node: dict, run_input: dict,
                           node_outputs: dict | None = None, *,
                           db: Any = None, user_id: str | None = None,
                           effect_ack_hash: str | None = None) -> dict:
    """Run ONE step with sample input (the canvas 'Test this step').

    Persists nothing. A pinned step returns its pinned value. Errors
    come back as data, not exceptions, so the canvas can show them
    next to the step.
    """
    if not isinstance(node, dict):
        raise WorkflowError(
            "That step could not be read. Open it in the "
            "builder and save it again.")
    validate_definition({"nodes": [node], "edges": []})
    if "pinned_output" in node:
        return {"status": "succeeded", "output": node["pinned_output"],
                "pinned": True, "error": None}
    # SB-02: testing one send step for real needs the owner's ack
    # bound to that exact step — a test click is not approval to
    # email/notify/POST to the shown destination.
    _refusal = send_gate_refusal(
        {"nodes": [node], "edges": []}, effect_ack_hash)
    if _refusal is not None:
        raise WorkflowError(_refusal)
    unresolved = _unresolved_template_refs(node, run_input or {},
                                           node_outputs or {})
    unresolved_field = ({"unresolved_refs": unresolved}
                        if unresolved else {})
    try:
        output = await asyncio.wait_for(
            _run_node(node, run_input or {}, node_outputs or {},
                      db=db, user_id=user_id),
            timeout=node.get("timeout_seconds", DEFAULT_TIMEOUT_SECONDS))
    except HumanInputNeeded as exc:
        return {"status": "awaiting_input", "output": None,
                "error": None, "prompt": exc.prompt,
                **unresolved_field}
    except Exception as exc:  # noqa: BLE001 — shown next to the step
        return {"status": "failed", "output": None,
                **unresolved_field,
                "error": _error_text(
                    exc, node_id=node.get("id"),
                    timeout=node.get("timeout_seconds",
                                     DEFAULT_TIMEOUT_SECONDS))}
    return {"status": "succeeded", "output": output, "error": None,
            **unresolved_field}


class NoModelAvailable(WorkflowError):
    """AI drafting asked for, but no model is connected (honest 409)."""


def normalize_draft_definition(  # noqa: PLR0912,PLR0915 — one branch per shape slip
        definition: Any) -> Any:
    """Weaker-model shape-slip repair for a drafted definition.

    P47-WORKFLOW-AGENT: extracted from ai_assist so the agent tools
    (create_workflow / update_workflow) repair exactly the same
    slips the canvas drafting path does — one repair, one truth.
    Normalise only unambiguous forms; full validate_definition
    still decides afterwards, and repair never invents a step.
    Non-dict input passes through for validation to refuse plainly.
    """
    from .tools.structured_fallback import _loads_tolerant  # noqa: PLC0415

    # P47-WORKFLOW-AGENT: the same unwraps ai_assist applied before
    # this extraction (definition nested as a JSON string, or wrapped
    # under definition/workflow/flow/automation), so a direct tool
    # call gets them too. Unwrap only; validation still decides.
    if isinstance(definition, str):
        definition = _loads_tolerant(definition)
    if isinstance(definition, dict) and "nodes" not in definition \
            and "steps" not in definition:
        for _wrap in ("definition", "workflow", "flow", "automation"):
            if isinstance(definition.get(_wrap), (dict, str)):
                definition = definition[_wrap]
                if isinstance(definition, str):
                    definition = _loads_tolerant(definition)
                break
    # P28-AUTO-AGENT weaker-model repair: nodes as an id-keyed
    # object ({"t": {"type": ...}}) and edges as [from, to] pairs
    # are shape slips, not new steps — normalise them, then the
    # same full validation below decides. Still never saved,
    # never activated.
    if isinstance(definition, dict):
        # P31-AUTO-AGENT shape slips: steps/connections for
        # nodes/edges, name for a node's id, source/target (or
        # from_node/to_node) for an edge's from/to. Normalise only
        # when the canonical field is missing — full validation
        # below still decides, and the draft is never saved or
        # activated.
        if "nodes" not in definition and isinstance(
                definition.get("steps"), list):
            definition = {
                **definition, "nodes": definition["steps"]}
        if "edges" not in definition and isinstance(
                definition.get("connections"), list):
            definition = {
                **definition,
                "edges": definition["connections"]}
        _raw_nodes = definition.get("nodes")
        if isinstance(_raw_nodes, list):
            definition = {**definition, "nodes": [
                {**node, "id": node["name"]}
                if isinstance(node, dict) and "id" not in node
                and isinstance(node.get("name"), str)
                and node["name"].strip()
                else node
                for node in _raw_nodes]}
        _nodes = definition.get("nodes")
        if isinstance(_nodes, dict):
            definition = {**definition, "nodes": [
                {"id": str(nid), **node}
                if isinstance(node, dict) and "id" not in node
                else node
                for nid, node in _nodes.items()]}
        _edges = definition.get("edges")
        if isinstance(_edges, list):
            def _edge(edge):
                if isinstance(edge, (list, tuple)) and len(edge) == 2 \
                        and all(isinstance(x, (str, int, float))
                                and not isinstance(x, bool)
                                for x in edge):
                    # P47: numeric pair endpoints ([1, 2]) match the
                    # numeric node ids repaired below.
                    def _pair_end(value):
                        if isinstance(value, (int, float)):
                            return str(int(value)) \
                                if float(value).is_integer() \
                                else str(value)
                        return value

                    return {"from": _pair_end(edge[0]),
                            "to": _pair_end(edge[1])}
                if isinstance(edge, dict) and not (
                        "from" in edge and "to" in edge):
                    _from = edge.get("source") or edge.get("from_node")
                    _to = edge.get("target") or edge.get("to_node")
                    if isinstance(_from, str) and isinstance(_to, str):
                        repaired = {**edge, "from": _from, "to": _to}
                        for _alias in ("source", "target",
                                       "from_node", "to_node"):
                            repaired.pop(_alias, None)
                        return repaired
                return edge

            definition = {**definition,
                                "edges": [_edge(e) for e in _edges]}
        # P43-AUTO-AGENT weaker-model repair: numeric node ids and
        # edge endpoints (steps numbered 1, 2, 3), cased/hyphenated
        # step types ("Trigger", "http-fetch") and a config nested
        # as a JSON string are shape slips, not new steps. Normalise
        # only unambiguous forms — a type maps only when the
        # normalised name is a real step type, a config only when it
        # parses to an object — then full validation below decides.
        # Still never saved, never activated.
        _nodes = definition.get("nodes")
        if isinstance(_nodes, list):
            def _node(node):
                if not isinstance(node, dict):
                    return node
                node = dict(node)
                if isinstance(node.get("id"), (int, float)) \
                        and not isinstance(node.get("id"), bool):
                    node["id"] = str(int(node["id"])) \
                        if float(node["id"]).is_integer() \
                        else str(node["id"])
                if isinstance(node.get("type"), str):
                    _type = node["type"].strip().lower() \
                        .replace("-", "_").replace(" ", "_")
                    if _type in NODE_TYPES:
                        node["type"] = _type
                if isinstance(node.get("config"), str):
                    _config = _loads_tolerant(node["config"])
                    if isinstance(_config, dict):
                        node["config"] = _config
                return node

            definition = {**definition,
                                "nodes": [_node(n) for n in _nodes]}
        _edges = definition.get("edges")
        if isinstance(_edges, list):
            def _endpoint(value):
                if isinstance(value, (int, float)) \
                        and not isinstance(value, bool):
                    return str(int(value)) \
                        if float(value).is_integer() else str(value)
                return value

            definition = {**definition, "edges": [
                {**e, "from": _endpoint(e.get("from")),
                 "to": _endpoint(e.get("to"))}
                if isinstance(e, dict) else e for e in _edges]}
        return definition


async def ai_assist(mode: str, description: str,
                    definition: dict | None = None, *,
                    db: Any = None, user_id: str | None = None) -> dict:
    """Describe-it drafting / editing / explaining / debugging (P9-AUTO).

    Uses whatever model the user has connected (any provider or a
    local model, via the existing gateway routing). The result is a
    DRAFT for the canvas: never saved, never activated — the human
    reviews, edits, and saves. With no model connected this raises
    NoModelAvailable; hand-building is unaffected.
    """
    if mode not in ("draft", "edit", "explain", "debug"):
        raise WorkflowError(
            "Choose what the AI should do: draft, edit, "
            "explain, or help fix the workflow.")
    if db is None:
        raise NoModelAvailable(
            "No model is connected yet. Connect any model "
            "(or a free local one) to draft with AI — "
            "building by hand works without one.")
    from .llm import default_model_id, stream_completion

    model = await default_model_id(db, user_id=user_id)
    if not model:
        raise NoModelAvailable(
            "No model is connected yet. Connect any model (or a free "
            "local one) to draft with AI — building by hand works "
            "without one.")
    from .graph_canvas import node_catalog

    catalogue = "; ".join(
        f"{e['type']} ({e['label']}): {e['description']}"
        for e in node_catalog())
    # FIX5-JARVIS: the raw definition (http Authorization, api
    # keys in step config) was sent to the model verbatim, while
    # get_workflow redacts it. Scrub before any prompt.
    from .undo_journal import scrub_payload

    safe_definition = scrub_payload(definition or {})
    if mode == "edit" and definition and \
            len(json.dumps(safe_definition, default=str)) > 6000:
        # FIX6-JARVIS: the edit prompt truncates the definition at
        # 6,000 chars, so the model drafted from a partial graph
        # and saving it silently dropped every step past the cut.
        raise WorkflowError(
            "This workflow is too large to edit from a description "
            "safely (its steps do not fit the drafting prompt), so "
            "nothing was changed. Edit it in Work > Workflows.")
    if mode in ("explain", "debug"):
        system = ("You explain Sangam automations in plain, friendly "
                  "language. Be brief and concrete.")
        user = (f"Automation definition (JSON):\n"
                f"{json.dumps(safe_definition, default=str)[:6000]}\n\n"
                f"Question: {description}")
        if mode == "debug":
            user += ("\nPoint at the most likely broken step and say "
                     "exactly what to change.")
    else:
        system = (
            "You draft Sangam automations. Reply with ONLY a JSON "
            "object: {\"name\": str, \"definition\": {\"nodes\": [...], "
            "\"edges\": [{\"from\": id, \"to\": id}]}}. Each node: "
            "{\"id\": short_id, \"type\": one of the step types, "
            "\"config\": {...}, \"x\": number, \"y\": number}. Start "
            "with a trigger step. Templates use {{input.name}} and "
            "{{nodes.step_id}}. Step types: " + catalogue)
        user = description
        if mode == "edit" and definition:
            user = (f"Current automation (JSON):\n"
                    f"{json.dumps(safe_definition, default=str)[:6000]}\n\n"
                    f"Change it as asked: {description}")
    parts: list[str] = []
    async for chunk in stream_completion(
            model, [{"role": "system", "content": system},
                    {"role": "user", "content": user}],
            db, temperature=0.2, user_id=user_id):
        parts.append(chunk if isinstance(chunk, str)
                     else (getattr(chunk, "text", None) or ""))
    text = "".join(parts).strip()
    if mode in ("explain", "debug"):
        if not text:
            # P27-AUTO-AGENT: an empty reply returned as an empty
            # "explanation" success.
            raise WorkflowError(
                "The model returned an empty reply — try again, or "
                "check the model connection.")
        return {"mode": mode, "explanation": text,
                "saved": False, "activated": False}
    cleaned = text.removeprefix("```json").removeprefix("```") \
        .removesuffix("```").strip()
    start, end = cleaned.find("{"), cleaned.rfind("}")
    if start < 0 or end <= start:
        raise WorkflowError(
            "The model did not return a usable draft — try describing "
            "it again, or build it by hand.")
    # P27-AUTO-AGENT weaker-model repair: trailing commas and
    # single-quoted (Python-dict-style) JSON are syntactic slips,
    # repaired by the same tolerant parser the tool-directive path
    # uses. The draft still passes full validation below and is
    # never saved or activated — repair never invents a step.
    from .tools.structured_fallback import _loads_tolerant  # noqa: PLC0415

    draft = _loads_tolerant(cleaned[start:end + 1])
    if isinstance(draft, list):
        draft = next((d for d in draft if isinstance(d, dict)), None)
    if not isinstance(draft, dict):
        raise WorkflowError(
            "The model did not return a usable draft — try describing "
            "it again, or build it by hand.")
    draft_definition = draft.get("definition") or draft
    if isinstance(draft_definition, dict) and "nodes" not in draft_definition:
        # P31-AUTO-AGENT: a weaker model wraps the definition under
        # workflow/flow/automation instead of definition.
        for _wrap in ("workflow", "flow", "automation"):
            if isinstance(draft_definition.get(_wrap), dict):
                draft_definition = draft_definition[_wrap]
                break
    if isinstance(draft_definition, str):
        # A weaker model sometimes nests the definition as a JSON
        # string; unwrap it, then validate as usual.
        draft_definition = _loads_tolerant(draft_definition)
    draft_definition = normalize_draft_definition(draft_definition)
    # The draft must pass the same validation as a hand-built flow
    # before it ever reaches the canvas.
    validate_definition(draft_definition)
    return {"mode": mode,
            "name": str(draft.get("name") or "AI draft")[:200],
            "definition": draft_definition,
            "saved": False, "activated": False}


async def event_trigger_fingerprint(  # noqa: PLR0912 — one branch per trigger kind
        kind: str, config: dict, db: Any,
        user_id: str) -> tuple[str, dict]:
    """Cheap 'did something new happen?' fingerprint + run input.

    Mirrors the P7-10 check-first idea: compare a small fingerprint,
    run the flow only on change. First sight is a baseline (the
    caller records it without firing), so enabling a trigger never
    replays history.
    """
    from sqlalchemy import func, select

    if kind == "email":
        from .email_inbox import EmailMessageRow

        # P11-AUTO-AGENT: unread count changed when mail was READ,
        # firing a "new email" flow for the opposite event.
        # P12-AUTO-AGENT: message ids are random hex, so max(id) almost
        # never moved for a genuinely new message (missed trigger) and
        # moved when the lexicographic-max row was deleted (phantom).
        # Key on the newest row's creation time instead; the poller
        # fires only when it advances, so deletions stay silent.
        # P46-PERF: this runs every 30 s scheduler tick per email
        # trigger. It was four queries, and the newest-row query
        # loaded the full row (body_text included) to read three
        # fields. One aggregate (unread/total/newest stamp) plus a
        # three-column newest row: same fingerprint, same payload.
        from sqlalchemy import case as _case  # noqa: PLC0415 — local, mirrors func/select above

        agg = (await db.execute(
            select(
                func.coalesce(func.sum(_case(
                    (EmailMessageRow.seen.is_(False), 1), else_=0)), 0),
                func.count(),
                func.max(EmailMessageRow.created_at),
            ).where(EmailMessageRow.user_id == user_id)
        )).one()
        unread, total, newest_created = agg[0], agg[1], agg[2]
        newest = (await db.execute(
            select(EmailMessageRow.id, EmailMessageRow.subject,
                   EmailMessageRow.sender).where(
                EmailMessageRow.user_id == user_id)
            .order_by(EmailMessageRow.created_at.desc(),
                      EmailMessageRow.id.desc())
            .limit(1))).first()
        payload = {"unread": unread,
                   "subject": newest.subject if newest else "",
                   "sender": newest.sender if newest else ""}
        stamp = (newest_created.isoformat()
                 if isinstance(newest_created, datetime)
                 else str(newest_created or ""))
        # Total count breaks same-instant ties; reading mail
        # changes neither stamp nor total. P23-AUTO-AGENT: the
        # newest row's id (hashed) breaks the remaining tie - one
        # row deleted and a new one arriving with the same stamp
        # and count never moved the fingerprint, so the new mail
        # was missed. _trigger_should_fire decides what a changed
        # id means (replacement fires, deletion stays silent).
        newest_id = (hashlib.sha256(
            str(newest.id).encode()).hexdigest()[:12]
            if newest else "")
        suffix = f"|{newest_id}" if newest_id else ""
        return f"email:{stamp}|{total or 0}{suffix}", payload
    if kind == "calendar":
        from .calendar_events import CalendarEvent

        today = datetime.now(UTC).date()
        # P46-PERF: columns the fingerprint/payload actually read —
        # full rows dragged every description along each 30 s tick.
        rows = (await db.execute(
            select(CalendarEvent.id, CalendarEvent.title,
                   CalendarEvent.starts_at, CalendarEvent.ends_at,
                   CalendarEvent.location).where(
                CalendarEvent.user_id == user_id,
                func.date(CalendarEvent.starts_at) == today.isoformat())
            .order_by(CalendarEvent.starts_at))).all()
        payload = {"events": [{"title": r.title,
                               "starts_at": r.starts_at.isoformat()}
                              for r in rows]}
        # No date in the fingerprint: midnight alone (same/empty set)
        # is not an event; today's set changing is.
        # P27-AUTO-AGENT: ids alone missed an event edited in place
        # (retitled / moved within today) — hash the visible fields
        # too. v2 prefix: a pre-upgrade stored fingerprint
        # re-baselines in _trigger_should_fire instead of firing
        # once spuriously on upgrade.
        digest = hashlib.sha256(json.dumps(
            [[r.id, r.title, r.starts_at.isoformat(),
              r.ends_at.isoformat() if r.ends_at else "",
              r.location or ""] for r in rows],
            sort_keys=True).encode()).hexdigest()[:16]
        return f"calendar:v2:{digest}", payload
    if kind == "chat":
        from .models import Chat, Message

        # P12-AUTO-AGENT: same random-hex-id trap as email — key on
        # the newest user message's creation time; the poller fires
        # only when it advances, so deleting a chat stays silent.
        row = (await db.execute(
            select(func.count(), func.max(Message.created_at))
            .join(Chat, Chat.id == Message.chat_id)
            .where(Chat.owner_id == user_id, Message.role == "user")
        )).one()
        stamp = (row[1].isoformat() if isinstance(row[1], datetime)
                 else str(row[1] or ""))
        # P23-AUTO-AGENT: newest-row id tie-break, as for email.
        newest_id_row = (await db.execute(
            select(Message.id)
            .join(Chat, Chat.id == Message.chat_id)
            .where(Chat.owner_id == user_id, Message.role == "user")
            .order_by(Message.created_at.desc(), Message.id.desc())
            .limit(1))).scalar_one_or_none()
        newest_id = (hashlib.sha256(
            str(newest_id_row).encode()).hexdigest()[:12]
            if newest_id_row else "")
        suffix = f"|{newest_id}" if newest_id else ""
        return (f"chat:{stamp}|{row[0]}{suffix}",
                {"messages": row[0]})
    if kind == "file":
        path = _workspace_path(str(config.get("path") or ""))
        # P46-PERF: the walk/stat/hash below is synchronous disk work
        # and ran on the event loop every 30 s tick per file trigger
        # — measured 320-403 ms with 0 event-loop ticks for a
        # 5,000-file tree, freezing chat and phone polls with it.
        # Same walk, same fingerprint, in a thread.
        return await asyncio.to_thread(
            _file_trigger_fingerprint, path, str(config.get("path") or ""))
    raise WorkflowError(
        "This workflow starts on something Sangam does "
        "not know. Choose how it should start in the "
        "builder.")


def _file_trigger_fingerprint(path, raw_path: str) -> tuple[str, dict]:
    """Synchronous file-trigger fingerprint (run via to_thread)."""
    if path.is_dir():
        # P27-AUTO-AGENT: top-level names only missed a change
        # in a subfolder. Walk recursively (bounded; symlinked
        # folders are not followed) with relative paths.
        # FIX33-D: sorted(path.rglob("*")) materialised EVERY
        # path in the tree before the 10,000-entry break could
        # run — a watched folder with node_modules/.venv paid
        # unbounded memory (30k files: 27.8 MB peak) on every
        # 30 s poll tick. Stream the walk and keep only the
        # smallest 10,000 relative paths (nsmallest's heap is
        # bounded; relative order == full-path order under one
        # root), then stat just those. Same entries, same
        # fingerprint.
        import heapq

        def _rel_files():
            for dirpath, dirnames, filenames in os.walk(path):
                # Never descend symlinked folders (rglob shape).
                dirnames[:] = [
                    d for d in dirnames
                    if not os.path.islink(os.path.join(dirpath, d))]
                for name in filenames:
                    full = os.path.join(dirpath, name)
                    if os.path.islink(full) or not os.path.isfile(full):
                        continue
                    yield os.path.relpath(full, path).replace(os.sep, "/")

        entries = []
        for rel in heapq.nsmallest(10_000, _rel_files()):
            stat = (path / rel).stat()
            entries.append((rel, stat.st_mtime_ns, stat.st_size))
        digest = hashlib.sha256(
            json.dumps(entries).encode()).hexdigest()[:16]
        return (f"file:v2:{digest}",
                {"files": [e[0] for e in entries]})
    if path.is_file():
        stat = path.stat()
        if stat.st_size <= 2 * 1024 * 1024:
            # P27-AUTO-AGENT: mtime+size missed a same-size
            # edit with a restored mtime (copy/touch -r). Hash
            # small files; large ones keep the stat fingerprint.
            # FIX33-D: stream the hash (stat-then-grow could load
            # a grown file whole); digest identical.
            hasher = hashlib.sha256()
            with path.open("rb") as fh:
                for chunk in iter(lambda: fh.read(1024 * 1024), b""):
                    hasher.update(chunk)
            digest = hasher.hexdigest()[:16]
            return (f"file:v2:{digest}",
                    {"path": raw_path})
        return (f"file:v2:{stat.st_mtime_ns}:{stat.st_size}",
                {"path": raw_path})
    return "file:missing", {"path": raw_path}


def _trigger_should_fire(  # noqa: PLR0911 — one return per event shape
        kind: str, previous: str, fingerprint: str) -> bool:
    """Did a genuinely new event happen, or did state just move?

    Email/chat fingerprints carry the newest row's creation stamp and
    fire only when it advances (a deletion moves it backwards). A
    stored stamp that does not parse (pre-P12 random-id fingerprints)
    is a format change: re-baseline silently. The file trigger fires
    on appearance/change, never on disappearance. Calendar keeps
    change semantics (today's set gaining or losing an event).
    """
    # P26-AUTO-AGENT: a corrupt stored fingerprint (non-text, from a
    # hand edit or an old shape) crashed this check AFTER the poller
    # had committed the new fingerprint — silently consuming the
    # event — or fired for a non-event. Re-baseline silently, like
    # an unparseable stamp.
    if not isinstance(previous, str) \
            or not isinstance(fingerprint, str):
        return False
    if kind in ("email", "chat"):
        def _stamp(value: str):
            text = value.split(":", 1)[1] if ":" in value else ""
            parts = text.split("|")
            stamp_text = parts[0] if parts else ""
            if not stamp_text:
                return None
            try:
                parsed = datetime.fromisoformat(stamp_text)
                count = int(parts[1]) if len(parts) > 1 and parts[1] else 0
            except ValueError:
                return "unparseable"
            if not parsed.tzinfo:
                parsed = parsed.replace(tzinfo=UTC)
            # P23-AUTO-AGENT: third segment is the newest row's id
            # hash; absent in pre-P23 stored fingerprints.
            row_id = parts[2] if len(parts) > 2 and parts[2] else None
            return (parsed, count, row_id)

        before, after = _stamp(previous), _stamp(fingerprint)
        if before == "unparseable" or after == "unparseable":
            return False
        if after is None:
            return False
        if before is None:
            return True
        if after[0] != before[0]:
            return after[0] > before[0]
        if after[1] != before[1]:
            # Same instant: count up is an arrival, count down a
            # deletion.
            return after[1] > before[1]
        # Same stamp, same count: a different newest row means one
        # was deleted and a genuinely new one arrived in the same
        # instant. A missing id on either side is a format change:
        # re-baseline silently rather than firing on upgrade.
        return bool(before[2] and after[2] and before[2] != after[2])
    if kind == "file":
        if fingerprint == "file:missing":
            return False
        # Appearance from missing fires. A recognised pre-v2
        # stored format (mtime:size or a 16-hex digest) meeting a
        # v2 fingerprint is an upgrade, not an event: re-baseline
        # once instead of firing spuriously (P23 precedent). Any
        # other changed state is a genuine change and fires.
        return not (fingerprint.startswith("file:v2:")
                    and re.fullmatch(
                        r"file:(\d+:\d+|[0-9a-f]{16})", previous))
    if kind == "calendar":
        # Same upgrade rule: pre-v2 state was "calendar:id,id".
        return not (fingerprint.startswith("calendar:v2:")
                    and not previous.startswith("calendar:v2:"))
    return True


async def poll_event_triggers(db: Any) -> int:  # noqa: PLR0912 — per-flow guards
    """Fire enabled event-triggered workflows whose fingerprint moved.

    State lives in definition.settings._trigger_state (internal;
    version is not bumped for a state write). Returns flows fired.
    """
    from sqlalchemy import literal_column, select

    from .models import Workflow

    # FIX30-C: light scan — every 30 s tick hauled and JSON-parsed
    # every event workflow's whole definition (100 x 60 KB in the
    # bench) to read the trigger config + stored fingerprint. SQL
    # extracts those two subtrees; the full row is fetched only
    # when the fingerprint moved (write/fire). Corrupt/non-object/
    # nodes-not-a-list rows are skipped untouched, as before
    # (P27-AUTO-AGENT: never overwrite a corrupt definition).
    _def = "workflows.definition_json"
    _valid = f"json_valid({_def}) = 1"
    rows = (await db.execute(
        select(
            Workflow.id, Workflow.user_id, Workflow.trigger,
            literal_column(f"CASE WHEN {_valid} THEN CASE WHEN "
                 f"json_type({_def}) = 'object' AND "
                 f"json_type({_def}, '$.nodes') = 'array' "
                 "THEN 1 ELSE 0 END ELSE 0 END").label("shape_ok"),
            literal_column(f"CASE WHEN {_valid} THEN "
                 f"json_type({_def}, '$.settings._trigger_state') END"
                 ).label("prev_type"),
            literal_column(f"CASE WHEN {_valid} THEN "
                 f"json_extract({_def}, '$.settings._trigger_state') END"
                 ).label("prev_value"),
            literal_column(
                 "(SELECT CASE WHEN "
                 "json_type(node.value, '$.config') = 'object' "
                 "THEN json_extract(node.value, '$.config') END FROM "
                 f"json_each(CASE WHEN {_valid} THEN CASE WHEN "
                 f"json_type({_def}, '$.nodes') = 'array' "
                 f"THEN {_def} ELSE '{{\"nodes\":[]}}' END "
                 "ELSE '{\"nodes\":[]}' END, '$.nodes') AS node "
                 "WHERE CASE WHEN node.type = 'object' THEN "
                 "json_extract(node.value, '$.type') END = 'trigger' "
                 "ORDER BY node.key LIMIT 1)").label("config_value"),
        ).where(
            Workflow.enabled.is_(True),
            Workflow.trigger.like("event:%")))).all()
    fired = 0
    fingerprint_cache: dict = {}
    for row in rows:
        # P16-AUTO-AGENT: the whole per-flow body is guarded — corrupt
        # stored state in one flow (e.g. settings that is not an
        # object) used to crash the poll and starve every later flow.
        wf_id = row.id
        try:
            if not row.shape_ok:
                continue
            kind = row.trigger[len("event:"):]
            config = {}
            if row.config_value:
                parsed_config = loads_or(row.config_value, None)
                if isinstance(parsed_config, dict):
                    config = parsed_config
            # FIX30-C: fingerprint once per (kind, owner, file path)
            # per tick — 100 email flows for one owner ran the same
            # two mailbox queries 100 times. Email/chat/calendar
            # fingerprints ignore config; file keys on its path.
            cache_key = (kind, row.user_id,
                         str(config.get("path") or "")
                         if kind == "file" else "")
            try:
                if cache_key not in fingerprint_cache:
                    fingerprint_cache[cache_key] = \
                        await event_trigger_fingerprint(
                            kind, config, db, row.user_id)
                fingerprint, payload = fingerprint_cache[cache_key]
                payload = dict(payload)
            except Exception:  # noqa: BLE001 — one bad flow never stops others
                continue
            if row.prev_type in ("object", "array"):
                previous = loads_or(row.prev_value, None)
            elif row.prev_type in ("true", "false"):
                previous = row.prev_type == "true"
            elif row.prev_type in (None, "null"):
                previous = None
            else:
                previous = row.prev_value
            if previous == fingerprint:
                continue
            wf = await db.get(Workflow, wf_id)
            if wf is None:
                continue
            definition = loads_or(wf.definition_json, None)
            if not isinstance(definition, dict) \
                    or not isinstance(definition.get("nodes"), list):
                continue
            settings_block = definition.get("settings")
            if not isinstance(settings_block, dict):
                settings_block = {}
                definition["settings"] = settings_block
            settings_block["_trigger_state"] = fingerprint
            wf.definition_json = json.dumps(definition)
            await db.commit()
            if previous is None:
                continue  # baseline: enabling never replays history
            if not _trigger_should_fire(kind, previous, fingerprint):
                # P12-AUTO-AGENT: the fingerprint moved backwards (the
                # newest row was deleted), the watched file disappeared,
                # or the stored state predates the current fingerprint
                # format — record the new baseline, do not fire a
                # "new event" flow for a non-event.
                continue
            # P16-AUTO-AGENT: the fingerprint above is already
            # committed (so a crash mid-run cannot re-fire), but a
            # fire that raises before any run row exists must not
            # consume the event silently — restore the previous
            # fingerprint so the next poll retries it, exactly like
            # the automation check state. If a run row WAS created,
            # the event is consumed and its record is the history.
            from sqlalchemy import func as _func  # noqa: PLC0415

            from .models import WorkflowRun as _WFR

            runs_before = (await db.execute(
                select(_func.count()).where(
                    _WFR.workflow_id == wf_id))).scalar() or 0
            try:
                await run_workflow_row(
                    wf, db, {"trigger": kind, **payload})
            except Exception:  # noqa: BLE001 — one bad flow never stops others
                try:
                    await db.rollback()
                    runs_after = (await db.execute(
                        select(_func.count()).where(
                            _WFR.workflow_id == wf_id))).scalar() or 0
                    if runs_after <= runs_before:
                        settings_block["_trigger_state"] = previous
                        # Reload: the rollback expired the row, and
                        # touching an expired async instance can raise.
                        fresh = await db.get(Workflow, wf_id)
                        if fresh is not None:
                            fresh.definition_json = json.dumps(definition)
                            await db.commit()
                except Exception:  # noqa: BLE001
                    try:
                        await db.rollback()
                    except Exception:  # noqa: BLE001
                        pass
                continue
            fired += 1
        except Exception:  # noqa: BLE001 — one bad flow never stops others
            try:
                await db.rollback()
            except Exception:  # noqa: BLE001
                pass
            continue
    return fired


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


def _finalize_values(outputs: dict, results: dict,
                     error: str | None) -> dict:
    """The terminal (or paused) state values for a run row.

    ``awaiting_input`` / ``paused`` stay open (``finished_at`` None)
    so the run can resume from its checkpoint; ``cancelled`` is
    terminal but keeps completed outputs; anything else is
    succeeded/failed with ``finished_at`` set.
    """
    values: dict[str, Any] = {}
    values["output_json"] = _json.dumps(outputs)
    values["node_results_json"] = _json.dumps(results)
    # P26-AUTO-AGENT: control sentinels need checkpoint evidence
    # (see _control_error_kind) — error text alone never pauses,
    # awaits or cancels a run, and never erases the failure.
    control = _control_error_kind(error, results)
    if control == "awaiting_input":
        values["error"] = None
        values["status"] = "awaiting_input"
        values["finished_at"] = None
    elif control == "paused":
        values["error"] = None
        values["status"] = "paused"
        values["finished_at"] = None
    elif control == "cancelled":
        values["error"] = None
        values["status"] = "cancelled"
        values["finished_at"] = datetime.now(UTC)
    else:
        partial = [nid for nid, result in (results or {}).items()
                   if isinstance(result, dict)
                   and result.get("status") in ("failed_branched",
                                                "failed_continued")]
        if error:
            values["error"] = error
            values["status"] = "failed"
        elif partial:
            # P11-AUTO-AGENT: the flow completed only because failures
            # were branched/continued past — say so in the terminal
            # status instead of a clean "succeeded".
            values["error"] = ("Finished, but these steps failed and the "
                         "flow continued past them: "
                         + ", ".join(sorted(partial)))
            values["status"] = "succeeded_with_errors"
        else:
            values["error"] = None
            values["status"] = "succeeded"
        values["finished_at"] = datetime.now(UTC)
    return values


def _finalize_run(run: Any, outputs: dict, results: dict, error: str | None) -> None:
    """Write the terminal (or paused) state onto a run row object
    (in-session callers: child runs, tests)."""
    for key, value in _finalize_values(outputs, results, error).items():
        setattr(run, key, value)


async def _finalize_run_conditional(  # noqa: PLR0913, PLR0917 — all inputs named
                                    db: Any, run: Any, outputs: dict,
                                    results: dict,
                                    error: str | None,
                                    cancel_pending: bool = False) -> bool:
    """P38-STRESS: executor finalize as one conditional UPDATE.

    The executor owns a ``running`` row; the old finalize mutated
    the ORM object and committed, so a cancel that finalized the
    just-paused run between the executor's refresh-check and its
    commit was overwritten back to ``paused`` (the cancel answered
    202 and nothing was cancelled). Now the UPDATE matches only a
    still-``running`` row — exactly one of executor/cancel wins,
    the loser refreshes and answers for the stored state. On a
    win the values mirror onto ``run``; no commit here, the caller
    commits event + notification atomically with the state.
    """
    from .models import WorkflowRun  # noqa: PLC0415 — lazy: models import cycle

    if cancel_pending and _control_error_kind(
            error, results) in ("paused", "awaiting_input"):
        # A cancel that arrived after the executor's last stop
        # check (flag still set at settle time) wins over the
        # paused/awaiting conclusion — the old code cleared the
        # flag in ``finally`` and wrote ``paused``, losing a cancel
        # that had answered 202. Completed outputs are kept, the
        # waiting node reads pending (the cancel-route shape).
        results = {key: dict(value) if isinstance(value, dict) else value
                   for key, value in results.items()}
        for result_row in results.values():
            if isinstance(result_row, dict) and result_row.get(
                    "status") == "awaiting_input":
                result_row["status"] = "pending"
                result_row["reason"] = "cancelled while waiting for input"
                result_row.pop("prompt", None)
        values = _finalize_values(outputs, results, error)
        values.update(status="cancelled", error=None,
                      finished_at=datetime.now(UTC))
    else:
        values = _finalize_values(outputs, results, error)
    result = await db.execute(
        _sa_update(WorkflowRun)
        .where(WorkflowRun.id == run.id, WorkflowRun.status == "running")
        .values(**values)
        .execution_options(synchronize_session=False))
    if result.rowcount != 1:
        await db.refresh(run)
        return False
    for key, value in values.items():
        setattr(run, key, value)
    return True


#: Run statuses that claim an idempotency key (P19-AUTO-AGENT): a
#: finished or in-flight run is the same operation; cancelled /
#: interrupted runs free the key for a genuine retry. Mirrors the
#: partial unique index on workflow_runs.
IDEMPOTENCY_CLAIM_STATUSES = (
    "pending", "running", "paused", "awaiting_input",
    "succeeded", "succeeded_with_errors", "failed")


async def _existing_idempotent_run(db: Any, workflow_id: str,
                                   idempotency_key: str) -> Any:
    """The run already claiming this key, oldest first, or None."""
    from sqlalchemy import select  # noqa: PLC0415 — lazy: models import cycle

    from .models import WorkflowRun  # noqa: PLC0415 — lazy: models import cycle

    return (await db.execute(
        select(WorkflowRun).where(
            WorkflowRun.workflow_id == workflow_id,
            WorkflowRun.idempotency_key == idempotency_key,
            WorkflowRun.status.in_(IDEMPOTENCY_CLAIM_STATUSES),
        ).order_by(WorkflowRun.started_at, WorkflowRun.id)
    )).scalars().first()


class DailyCapReached(WorkflowError):
    """The workflow's daily run cap is already used up today.

    Distinct from a plain WorkflowError (a stored cap setting that
    is not a valid number) so routes can answer 429 for "cap
    reached" and 422 for "fix the setting".
    """


def daily_cap_from_definition(definition: Any, wf_name: str) -> int | None:
    """The stored ``max_runs_per_day`` cap, or None when uncapped.

    P27-AUTO-AGENT fail-closed rule, shared by every run path
    (P28-AUTO-AGENT: the manual route had kept its own fail-open
    copy): a stored cap save-time validation would refuse raises
    instead of silently never capping.
    """
    settings_block = definition.get("settings") \
        if isinstance(definition, dict) else None
    cap = settings_block.get("max_runs_per_day") \
        if isinstance(settings_block, dict) else None
    if cap is None:
        return None
    if not isinstance(cap, int) or isinstance(cap, bool) \
            or not 1 <= cap <= 10_000:
        raise WorkflowError(
            f"Workflow {wf_name} did not run: its daily cap "
            "setting is not a valid number. Fix it in the "
            "automation settings.")
    return cap


async def claim_workflow_run(db: Any, run: Any,
                             cap: int | None) -> Any:
    """Insert ``run`` iff today's count is under ``cap`` — atomically.

    P28-AUTO-AGENT (the P27 leftover): count-then-create let two
    concurrent runs both pass the count and both spend. With a cap,
    the insert itself carries the count as a ``WHERE`` on an
    ``INSERT ... SELECT``, so the database decides in one statement
    under its write lock (SQLite serialises writers; the busy
    timeout waits instead of erroring). On other dialects the
    workflow row is locked ``FOR UPDATE`` first, serialising
    claimants for that workflow inside the transaction. Returns the
    persisted run row, or None when the cap is already reached
    (nothing was inserted). Uncapped runs insert as before.
    Idempotency-key collisions still raise IntegrityError for the
    caller to resolve to the winner's run.
    """
    if cap is None:
        db.add(run)
        await db.flush()
        return run
    from sqlalchemy import DateTime as _DT  # noqa: PLC0415
    from .tolerant_types import TolerantString as _Str  # FIX4-REL
    from .tolerant_types import TolerantText as _Txt  # FIX4-REL
    from sqlalchemy import func as _func  # noqa: PLC0415
    from sqlalchemy import insert as _insert  # noqa: PLC0415
    from sqlalchemy import literal as _literal  # noqa: PLC0415
    from sqlalchemy import select as _select  # noqa: PLC0415
    from sqlalchemy.exc import OperationalError  # noqa: PLC0415

    from .models import Workflow, WorkflowRun  # noqa: PLC0415

    # Scalars first: a rollback below expires the ORM objects.
    values = {
        "id": run.id, "workflow_id": run.workflow_id,
        "user_id": run.user_id, "status": run.status,
        "input_json": run.input_json or "{}",
        "output_json": run.output_json or "{}",
        "node_results_json": run.node_results_json or "{}",
        "error": run.error, "idempotency_key": run.idempotency_key,
        "replay_of": run.replay_of, "started_at": run.started_at,
        "finished_at": run.finished_at,
    }
    types = {"error": _Txt, "idempotency_key": _Str,
             "replay_of": _Str, "finished_at": _DT}
    for attempt in range(5):
        try:
            bind = getattr(db, "bind", None)
            dialect = bind.dialect.name if bind is not None else ""
            if dialect and dialect != "sqlite":
                await db.execute(
                    _select(Workflow.id)
                    .where(Workflow.id == values["workflow_id"])
                    .with_for_update())
            today = datetime.now(UTC).date().isoformat()
            count = _select(_func.count()).where(
                WorkflowRun.workflow_id == values["workflow_id"],
                _func.date(WorkflowRun.started_at) == today,
            ).scalar_subquery()
            columns = list(values)
            stmt = _insert(WorkflowRun).from_select(
                columns,
                _select(*[
                    _literal(values[col], type_=types[col])
                    if col in types else _literal(values[col])
                    for col in columns
                ]).where(count < cap))
            result = await db.execute(stmt)
            if result.rowcount != 1:
                return None
            return await db.get(WorkflowRun, values["id"])
        except OperationalError as exc:
            # A read snapshot taken before a concurrent writer
            # committed cannot upgrade to a write in SQLite
            # (busy-snapshot): roll back and re-claim against the
            # fresh count instead of erroring the run.
            if "lock" not in str(exc).lower() \
                    and "busy" not in str(exc).lower():
                raise
            await db.rollback()
            if attempt == 4:
                raise
            await asyncio.sleep(0.05 * (attempt + 1))
    return None  # pragma: no cover — the loop always returns/raises


async def _daily_cap_refusal(db: Any, wf_id: str, wf_name: str,
                             cap: int) -> DailyCapReached:
    """The plain refusal for a lost claim, with today's real count."""
    from sqlalchemy import func as _func  # noqa: PLC0415

    from .models import WorkflowRun  # noqa: PLC0415

    today = datetime.now(UTC).date().isoformat()
    count = (await db.execute(
        _sa_select(_func.count()).where(
            WorkflowRun.workflow_id == wf_id,
            _func.date(WorkflowRun.started_at) == today))).scalar_one()
    return DailyCapReached(
        f"Workflow {wf_name} already ran {count} time(s) "
        f"today (its daily cap is {cap}), so this run was "
        "not started.")


async def run_workflow_row(wf: Any, db: Any, run_input: dict,
                           *, idempotency_key: str | None = None,
                           replay_of: str | None = None,
                           on_node_done=None, should_stop=None,
                           schedule_note: str = "") -> Any:
    """Persist + execute one workflow run (used by routes and scheduler).

    Idempotency: if ``idempotency_key`` matches a finished or in-flight run of the
    same workflow, that run is returned without re-executing.

    Synchronous execution: the caller awaits the whole run. Manual
    runs, replays and resumes use the background executor instead
    (D-WF-2); this stays the path for webhooks and the scheduler.
    """
    from sqlalchemy.exc import IntegrityError  # noqa: PLC0415 — lazy: models import cycle

    from .models import WorkflowRun  # noqa: PLC0415 — lazy: models import cycle

    # P19-AUTO-AGENT: an empty key is no key (it would otherwise be
    # stored and collide with every other empty key).
    idempotency_key = idempotency_key or None
    wf_id = wf.id  # scalar: a rollback below expires the row
    if idempotency_key:
        existing = await _existing_idempotent_run(
            db, wf.id, idempotency_key)
        if existing:
            return existing
    # D-STAB6-3: a corrupt stored definition cannot run — raise the
    # WorkflowError callers already turn into a failed run.
    definition = loads_or(wf.definition_json, None)
    if not isinstance(definition, dict):
        raise WorkflowError(
            f"'{wf.name}' could not be read, so it cannot "
            "run. Open it in the builder and save it again.")
    # SB-02 disabled-means-disabled at the shared synchronous choke
    # point (scheduler, event trigger, webhook, devqa resume): a
    # workflow switched off after queueing/selection does not run.
    if not getattr(wf, "enabled", False):
        raise WorkflowError(
            f"'{wf.name}' is switched off, so it did not run. "
            "Switch it on first (confirming any send steps) if it "
            "should run.")
    # P27-AUTO-AGENT: the daily run cap was enforced only on the
    # manual run route — scheduler, event-trigger and webhook runs
    # bypassed it and kept spending. Enforce it here, the one path
    # all three share (an idempotent replay above already returned
    # its existing run, so it never double-counts). A stored cap
    # save-time validation would refuse fails closed, like every
    # other spend cap. Resume/replay are the owner's explicit
    # action on an existing run and stay uncapped by design.
    # P28-AUTO-AGENT: the count and the run creation are one atomic
    # claim (claim_workflow_run), so concurrent runs cannot both
    # pass the count and both spend.
    wf_name = wf.name
    wf_user_id = wf.user_id
    _cap = None if replay_of else daily_cap_from_definition(
        definition, wf_name)
    run = WorkflowRun(
        id=f"wfr-{uuid.uuid4().hex[:12]}",
        workflow_id=wf_id,
        user_id=wf_user_id,
        status="running",
        input_json=_json.dumps(run_input),
        idempotency_key=idempotency_key,
        replay_of=replay_of,
        started_at=datetime.now(UTC),
    )
    try:
        claimed = await claim_workflow_run(db, run, _cap)
        if claimed is None:
            # P28-AUTO-AGENT: a concurrent request with the same
            # idempotency key may have claimed the last cap slot —
            # that run IS this operation, not a cap refusal.
            if idempotency_key:
                existing = await _existing_idempotent_run(
                    db, wf_id, idempotency_key)
                if existing is not None:
                    return existing
            raise await _daily_cap_refusal(db, wf_id, wf_name, _cap)
        run = claimed
        await _record_workflow_event(db, run, "run.started",
                                     f"Workflow {wf_name} started"
                                     + (f" (replay of {replay_of})" if replay_of else "")
                                     + (f". {schedule_note}" if schedule_note else ""))
        # P12-AUTO-AGENT: commit the running row before executing, like
        # the background path — otherwise a synchronous run is invisible
        # (unpollable, uncancellable) to every other session until it
        # finishes, and a crash mid-run leaves no record at all.
        await db.commit()
    except IntegrityError:
        # P19-AUTO-AGENT: a concurrent request with the same
        # idempotency key inserted first (the partial unique index
        # refused this row). That run IS this operation: return it
        # instead of executing a duplicate or erroring.
        await db.rollback()
        if idempotency_key:
            existing = await _existing_idempotent_run(
                db, wf_id, idempotency_key)
            if existing is not None:
                return existing
        raise
    # Live checkpoint per node, same as the background executor, so
    # status is readable mid-run and an interrupted step's record is
    # durable. A caller-supplied on_node_done still runs.
    checkpoint_results: dict = {}
    checkpoint_outputs: dict = {}

    async def _persist(nid: str, result: dict) -> None:
        checkpoint_results[nid] = result
        if result.get("status") in ("succeeded", "failed_branched",
                                    "failed_continued"):
            checkpoint_outputs[nid] = result.get("output")
        run.node_results_json = _json.dumps(checkpoint_results)
        run.output_json = _json.dumps(checkpoint_outputs)
        try:
            await db.commit()
        except Exception:
            await db.rollback()
            await db.refresh(run)
            run.node_results_json = _json.dumps(checkpoint_results)
            run.output_json = _json.dumps(checkpoint_outputs)
            await db.commit()
        if on_node_done is not None:
            import inspect as _inspect

            outcome = on_node_done(nid, result)
            if _inspect.isawaitable(outcome):
                await outcome

    # P12-AUTO-AGENT: synchronous-path runs (scheduler, webhook, event
    # trigger) honour pause/cancel for their own run id too — before
    # this only background runs wired the flags, so pressing Cancel on
    # a scheduled run did nothing until it finished by itself. A
    # caller-supplied should_stop still wins at boundaries.
    def _boundary_stop() -> str | None:
        if should_stop is not None:
            action = should_stop()
            if action in ("pause", "cancel"):
                return action
        probe_action = workflow_run_stop_probe(run.id)()
        if probe_action is not None:
            clear_workflow_run_controls(run.id)
        return probe_action

    try:
        outputs, results, error = await execute_definition(
            definition, run_input, db=db, user_id=wf_user_id,
            on_node_done=_persist, should_stop=_boundary_stop,
            stop_probe=workflow_run_stop_probe(run.id),
            intent_scope=run.id,
            _subworkflow_chain=(wf_id,),
            effect_ack_hash=getattr(wf, "effect_ack_hash", None))
    except WorkflowError as exc:
        outputs, results, error = {}, {}, str(exc)
    finally:
        # P38-STRESS: capture a late cancel before clearing flags.
        cancel_pending = is_workflow_run_cancel_requested(run.id)
        clear_workflow_run_controls(run.id)
    if not await _finalize_run_conditional(db, run, outputs, results,
                                           error,
                                           cancel_pending=cancel_pending):
        # P38-STRESS: a cancel/reconcile finalized first; its event
        # and notification already landed — return the stored row.
        await db.commit()
        return run
    await _record_workflow_event(
        db, run,
        {"awaiting_input": "run.awaiting_input", "paused": "run.paused",
         "cancelled": "run.cancelled", "failed": "run.failed",
         "succeeded": "run.succeeded",
         "succeeded_with_errors": "run.succeeded_with_errors"}.get(run.status, f"run.{run.status}"),
        run.error or "")
    # SG-0647 (D-SN-9b): the completion/attention notification records
    # in the same commit as the run's terminal state, so the two can
    # never split — even when the run failed.
    from .notifications import record_workflow_run_notification

    await record_workflow_run_notification(db, run, wf_name)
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
        raise WorkflowError(
            "This run cannot be continued from where it "
            "stopped. Start the workflow again instead.")
    from sqlalchemy import select  # noqa: PLC0415 — lazy: models import cycle
    from sqlalchemy.exc import IntegrityError  # noqa: PLC0415 — lazy: models import cycle

    from .models import WorkflowRun  # noqa: PLC0415 — lazy: models import cycle

    # P19-AUTO-AGENT: one live resume per parent. A double-click (or
    # a second tab) resuming the same paused run used to create two
    # live resumed runs executing the remaining steps twice. The
    # partial unique index enforces this under concurrency; this
    # check gives the plain-language refusal. A settled resume
    # (failed/succeeded/cancelled) frees the parent for a new attempt.
    live_resume = (await db.execute(
        select(WorkflowRun).where(
            WorkflowRun.replay_of == old_run.id,
            WorkflowRun.idempotency_key.like(
                f"{_RESUME_SCOPE_PREFIX}%"),
            WorkflowRun.status.in_(
                ["pending", "running", "paused", "awaiting_input"]),
        ).order_by(WorkflowRun.started_at, WorkflowRun.id)
    )).scalars().first()
    if live_resume is not None:
        raise WorkflowError(
            "This run is already being continued. Wait "
            "for that to finish, or continue that run "
            "instead.")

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
    # Succeeded nodes are reused, and so are branched/continued
    # failures (terminal handled outcomes — P11-AUTO-AGENT); failed /
    # skipped / pending / awaiting nodes are (re-)evaluated against
    # the merged input.
    resume_results = {nid: r for nid, r in old_results.items()
                      if isinstance(r, dict) and r.get("status") in
                      ("succeeded", "failed_branched", "failed_continued")}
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
        # P15-AUTO-AGENT: resume inherits the original logical run's
        # intent scope, so a step that landed before the pause/failure
        # is recognised on resume instead of duplicated. (Replay and
        # re-run-from-step deliberately do not inherit.)
        idempotency_key=(
            f"{_RESUME_SCOPE_PREFIX}{intent_scope_for_run(old_run)}"),
        started_at=datetime.now(UTC),
    )
    db.add(run)
    try:
        await db.flush()
    except IntegrityError as exc:
        # P19-AUTO-AGENT: a concurrent resume inserted first.
        await db.rollback()
        raise WorkflowError(
            "This run is already being continued. Wait "
            "for that to finish, or continue that run "
            "instead.") from exc
    # P14-AUTO-AGENT: the event must not claim reuse for checkpoint
    # steps that were edited since the old run — those (and anything
    # downstream) run again in execute_definition.
    stale_checkpoint: set = set()
    try:
        _definition = _expanded(loads_or(wf.definition_json, {}))
        _order = validate_definition(_definition)
        _changed, stale_checkpoint = _stale_checkpoint_nodes(
            _definition, _order, resume_results)
    except Exception:  # noqa: BLE001 — invalid edited definition:
        stale_checkpoint = set()  # execution surfaces that honestly
    reused = len([nid for nid in resume_results
                  if nid not in stale_checkpoint])
    await _record_workflow_event(
        db, run, "run.resumed",
        f"Resumed from {old_run.id} ({old_run.status}); "
        f"{reused} node(s) reused from checkpoint"
        + (f"; {len(stale_checkpoint & set(resume_results))} "
           "checkpoint node(s) changed since the run and will run "
           "again" if stale_checkpoint & set(resume_results) else "")
        + ("; input redirected" if input_patch else ""))
    clear_workflow_run_controls(old_run.id)
    await db.commit()
    await db.refresh(run)
    return run


async def execute_workflow_run_background(run_id: str, user_id: str) -> None:
    """Background executor (D-WF-2, SG-0637): runs a pre-created run
    row on its own session, persisting the checkpoint after every
    node (D-WF-3) and honouring pause/cancel flags between nodes and
    mid-node (D-WF-4, P12-AUTO-AGENT). Never raises: a failure to load the run is a no-op,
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

            async def _fail_honestly(message: str) -> None:
                # P16-AUTO-AGENT: corrupt stored state (or a deleted
                # workflow) used to kill this executor silently and
                # leave the run "running" until a restart — record
                # the failure on the run itself, with its event and
                # notification, like every other terminal state.
                if not await _finalize_run_conditional(
                        db, run, {}, {}, message):
                    await db.commit()
                    return
                await _record_workflow_event(db, run, "run.failed", message)
                try:
                    from .notifications import (
                        record_workflow_run_notification,
                    )

                    await record_workflow_run_notification(
                        db, run, wf.name if wf is not None
                        else run.workflow_id)
                except Exception:  # noqa: BLE001 — failure still records
                    pass
                await db.commit()

            if wf is None:
                await _fail_honestly(
                    "This run's workflow no longer exists, so it "
                    "cannot run.")
                return
            definition = loads_or(wf.definition_json, None)
            if not isinstance(definition, dict):
                await _fail_honestly(
                    f"'{wf.name}' could not be read, so it "
                    "cannot run. Open it in the builder and "
                    "save it again.")
                return
            # SB-02: re-check at execution time, not only at queue
            # time — a workflow switched off (or whose send ack no
            # longer matches its edited definition) after this run
            # was queued must not fire send/spend steps.
            if not getattr(wf, "enabled", False):
                await _fail_honestly(
                    f"'{wf.name}' is switched off, so this run did "
                    "not run. Switch it on first (confirming any "
                    "send steps), then run it again.")
                return
            _refusal = send_gate_refusal(
                definition, getattr(wf, "effect_ack_hash", None))
            if _refusal is not None:
                # Checkpoint-reused send steps already fired under
                # the ack that was valid then; only refuse when a
                # send step would still run. execute_definition
                # applies that finer rule — here refuse only when
                # there is no checkpoint at all.
                _checkpoint = loads_or(
                    run.node_results_json or "{}", None)
                if not (isinstance(_checkpoint, dict) and _checkpoint):
                    await _fail_honestly(_refusal)
                    return
            run_input = loads_or(run.input_json or "{}", None)
            # Resume-from-checkpoint runs carry their checkpoint in the
            # new row's node_results/output (written by the route when
            # it creates the resumed run); ordinary runs start empty.
            resume_results = loads_or(run.node_results_json or "{}", None)
            resume_outputs = loads_or(run.output_json or "{}", None)
            for _label, _value in (("run input", run_input),
                                   ("checkpoint results", resume_results),
                                   ("checkpoint outputs", resume_outputs)):
                if not isinstance(_value, dict):
                    await _fail_honestly(
                        "This run's saved progress could not "
                        "be read, so it cannot be continued. "
                        "Start a fresh run instead.")
                    return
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
                if result.get("status") in ("succeeded", "failed_branched",
                                            "failed_continued"):
                    checkpoint_outputs[nid] = result.get("output")
                run.node_results_json = _json.dumps(checkpoint_results)
                run.output_json = _json.dumps(checkpoint_outputs)
                try:
                    await db.commit()
                except Exception:
                    # P12-AUTO-AGENT: a step interrupted mid-write can
                    # leave the session unusable; roll its partial work
                    # back and persist the checkpoint on a clean
                    # session instead of losing the whole run record.
                    await db.rollback()
                    await db.refresh(run)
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
                    stop_probe=workflow_run_stop_probe(run_id),
                    resume_outputs=resume_outputs or None,
                    resume_results=resume_results or None,
                    intent_scope=intent_scope_for_run(run),
                    _subworkflow_chain=(wf.id,),
                    effect_ack_hash=getattr(
                        wf, "effect_ack_hash", None))
            except WorkflowError as exc:
                outputs, results, error = {}, {}, str(exc)
            except Exception as exc:  # noqa: BLE001 — executor crash is a run failure, never a lost run
                outputs, results, error = (checkpoint_outputs,
                                           checkpoint_results,
                                           _error_text(exc))
                try:
                    await db.rollback()
                    await db.refresh(run)
                except Exception:  # noqa: BLE001 — finalize still tries
                    pass
            finally:
                # The probe is non-consuming; once the run settles its
                # flags must not linger (a resume is a new run id, but
                # a stale flag would misreport a later control call).
                # P38-STRESS: capture a late cancel before clearing.
                cancel_pending = is_workflow_run_cancel_requested(run_id)
                clear_workflow_run_controls(run_id)
            # P12-AUTO-AGENT + P38-STRESS: a cancel of the
            # just-paused/awaiting run may have finalized it while
            # this executor was settling; the conditional finalize
            # (still-running only) never overwrites that terminal
            # state with "paused" — the old refresh-check left a
            # race window between the check and the commit.
            if not await _finalize_run_conditional(
                    db, run, outputs, results, error,
                    cancel_pending=cancel_pending):
                if run.status == "cancelled" and _control_error_kind(
                        error, results) in ("paused", "awaiting_input"):
                    await db.execute(
                        _sa_update(WorkflowRun)
                        .where(WorkflowRun.id == run.id,
                               WorkflowRun.status == "cancelled")
                        .values(node_results_json=_json.dumps(results),
                                output_json=_json.dumps(outputs))
                        .execution_options(synchronize_session=False))
                await db.commit()
                return
            await _record_workflow_event(
                db, run,
                {"awaiting_input": "run.awaiting_input", "paused": "run.paused",
                 "cancelled": "run.cancelled", "failed": "run.failed",
                 "succeeded": "run.succeeded",
         "succeeded_with_errors": "run.succeeded_with_errors"}.get(run.status, f"run.{run.status}"),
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
            reconciled = 0
            for run in rows:
                # P38-STRESS: conditional per row; only wins get the
                # event/notification and are counted.
                error = ("Run was interrupted by an application restart; "
                         "resume from its checkpoint to continue.")
                finished_at = datetime.now(UTC)
                result = await db.execute(
                    _sa_update(WorkflowRun)
                    .where(WorkflowRun.id == run.id,
                           WorkflowRun.status == "running")
                    .values(status="interrupted", error=error,
                            finished_at=finished_at)
                    .execution_options(synchronize_session=False))
                if result.rowcount != 1:
                    continue
                reconciled += 1
                run.status = "interrupted"
                run.error = error
                run.finished_at = finished_at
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
            return reconciled
    except Exception:
        return 0


async def run_due_workflows_once(db: Any,
                                 now: datetime | None = None) -> list[dict]:
    """One scheduler tick: run due scheduled workflows (P13).

    Extracted from the opt-in loop so the tick itself is testable.
    A due slot runs once, late; later slots that also passed while
    Sangam was off are skipped (never a burst catch-up) and counted
    into the run's started event, so history says plainly how many
    scheduled runs were missed instead of them vanishing.
    """
    from sqlalchemy import select

    from .automations import missed_runs_note, missed_schedule_slots
    from .models import Workflow

    now = now or datetime.now(UTC)
    rows = (await db.execute(
        select(Workflow).where(
            Workflow.enabled.is_(True),
            Workflow.trigger != "manual",
            Workflow.next_run.is_not(None),
            Workflow.next_run <= now,
        )
    )).scalars().all()
    await poll_event_triggers(db)
    results: list[dict] = []
    for wf in rows:
        due_at = wf.next_run
        # RK-A: the schedule timezone lives in the definition; an
        # unknown stored timezone must not silently become UTC.
        # The due run does not start, the person is told plainly,
        # and no next start is armed until they fix it and save.
        try:
            tz_name = workflow_timezone(
                loads_or(wf.definition_json, {}))
        except WorkflowError as exc:
            try:
                from .notifications import (
                    dedup_key_for_workflow_slot, record_notification)

                await record_notification(
                    db, user_id=wf.user_id,
                    dedup_key=dedup_key_for_workflow_slot(
                        wf.id, due_at),
                    kind="workflow_failed",
                    title=f"Workflow {wf.name} did not start",
                    body=(f"{exc} It did not run, and no next "
                          "start is set until the timezone is "
                          "fixed and saved."),
                    source_type="workflow", source_id=wf.id)
            except Exception:  # noqa: BLE001 — tick never dies
                pass
            wf.next_run = None
            await db.commit()
            results.append({"workflow_id": wf.id, "name": wf.name,
                            "ok": False, "run_id": None,
                            "missed_runs": 0})
            continue
        missed = missed_schedule_slots(
            wf.trigger, due_at, now, tz_name=tz_name)
        run_id = None
        ok = True
        try:
            # P11-AUTO-AGENT: the due slot is the idempotency key, so
            # a crash/re-tick of the same slot returns the existing
            # run instead of executing the flow twice.
            slot_key = (f"sched:{wf.id}:"
                        f"{due_at.isoformat() if due_at else ''}")
            run = await run_workflow_row(
                wf, db, {},
                idempotency_key=slot_key,
                schedule_note=missed_runs_note(missed).strip())
            run_id = run.id
            ok = run.status not in ("failed",)
        except Exception as exc:
            ok = False
            # SG-0647 (D-SN-9d): a scheduler execution that raises is
            # still recorded. ``run_workflow_row`` creates the run
            # row FIRST, so a raise after that leaves a stuck
            # "running" run row in this session — the query below
            # flushes it into view, and the run-keyed attention
            # notification records it (the iteration-end commit
            # persists both). Only when no run row exists at all (the
            # raise happened before creation) is the slot-keyed
            # failure notification used, so a re-tick of the same due
            # slot dedups. Best effort: a broken session fails the
            # recording and the iteration-end commit, and the next
            # tick retries the still-due workflow.
            try:
                from .models import WorkflowRun as _WFR

                from .notifications import (
                    dedup_key_for_workflow_slot,
                    record_notification,
                    record_workflow_run_notification,
                )

                # P19-AUTO-AGENT: only THIS slot's run may be
                # finalised here — any other running run of the
                # workflow (a concurrent manual run) is not this
                # failure and must be left alone.
                stuck = (await db.execute(
                    select(_WFR).where(
                        _WFR.workflow_id == wf.id,
                        _WFR.status == "running",
                        _WFR.idempotency_key == slot_key,
                    ).order_by(_WFR.started_at.desc())
                )).scalars().first()
                if stuck is not None:
                    # The raise left a "running" run row: it genuinely
                    # failed, so finalize it as failed (with its
                    # event) instead of leaving a stale "running"
                    # row — the notification then records the failure.
                    stuck.status = "failed"
                    stuck.error = (missed_runs_note(missed)
                                   + _plain_failure_text(exc))[:500]
                    stuck.finished_at = datetime.now(UTC)
                    run_id = stuck.id
                    await _record_workflow_event(
                        db, stuck, "run.failed", stuck.error)
                    await record_workflow_run_notification(db, stuck, wf.name)
                else:
                    await record_notification(
                        db, user_id=wf.user_id,
                        dedup_key=dedup_key_for_workflow_slot(wf.id, due_at),
                        kind="workflow_failed",
                        title=f"Workflow {wf.name} failed",
                        body=(missed_runs_note(missed)
                              + "The scheduled workflow run "
                                "failed before starting. "
                                + _plain_failure_text(exc)),
                        source_type="workflow", source_id=wf.id)
            except Exception:  # noqa: BLE001 — the tick never dies
                pass
        wf.next_run = workflow_next_run(
            wf.trigger, loads_or(wf.definition_json, {}), now)
        await db.commit()
        results.append({"workflow_id": wf.id, "name": wf.name,
                        "ok": ok, "run_id": run_id,
                        "missed_runs": missed})
    return results


async def start_workflow_scheduler(app=None) -> None:
    """Scheduled workflow loop (Round L owner switch).

    Every 30s, if scheduled runs are on (the owner's in-app
    switch or the operator env opt-in), runs enabled workflows
    whose trigger is not manual and whose next_run has passed.
    Off by default; the loop itself only wakes to check the
    switch, so turning it on in the UI needs no restart and a
    stock Sangam never gets surprise runs.
    """
    while True:
        await asyncio.sleep(30)
        try:
            from .database import AsyncSessionLocal
            from .scheduled_runs import enabled

            async with AsyncSessionLocal() as db:
                if await enabled(db):
                    await run_due_workflows_once(db)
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


def make_definition_differ(new: dict):
    """A ``definition_diff(old, new)`` with the new side precomputed.

    FIX43-D: the versions list diffs up to 50 stored definitions
    against the same current one; the old shape re-extracted and
    re-serialised every current node for every version. The
    returned callable produces byte-identical diffs."""
    def nodes_of(d):
        return {n["id"]: n for n in (d or {}).get("nodes") or []
                if isinstance(n, dict) and n.get("id")}
    def edges_of(d):
        return {(e.get("from"), e.get("to")) for e in (d or {}).get("edges") or []
                if isinstance(e, dict)}
    new_n, new_e = nodes_of(new), edges_of(new)
    new_dumps = {nid: json.dumps(node, sort_keys=True)
                 for nid, node in new_n.items()}

    def differ(old: dict) -> dict:
        old_n, old_e = nodes_of(old), edges_of(old)
        changed = []
        for nid in sorted(old_n.keys() & new_n.keys()):
            if json.dumps(old_n[nid], sort_keys=True) != new_dumps[nid]:
                fields = sorted(k for k in set(old_n[nid]) | set(new_n[nid])
                                if old_n[nid].get(k) != new_n[nid].get(k))
                changed.append({"id": nid, "fields": fields})
        return {
            "added_nodes": sorted(new_n.keys() - old_n.keys()),
            "removed_nodes": sorted(old_n.keys() - new_n.keys()),
            "changed_nodes": changed,
            "added_edges": [list(e) for e in sorted(new_e - old_e)],
            "removed_edges": [list(e) for e in sorted(old_e - new_e)],
        }

    return differ


def definition_diff(old: dict, new: dict) -> dict:
    """Deterministic node/edge diff between two definitions."""
    return make_definition_differ(new)(old)


BUNDLE_FORMAT = "sangam-workflow-bundle"

# P10-AUTO: literal credentials typed into a step (an Authorization
# header, an api_key field) must never ride along in an exported
# bundle. Saved credentials are referenced by integration_id — an
# opaque id, not a secret — and stay; the importer re-links their own.
# P23-AUTO-AGENT: session/private/signing/encryption key names were
# missing, so a bundle could carry them while claiming no secrets
# were included. ``pin``/``otp`` are segment-bounded so
# ``pinned_output``/``shipping`` stay readable.
_SECRET_KEY_RE = re.compile(
    r"(authorization|api[_-]?key|access[_-]?token|refresh[_-]?token|"
    r"password|passwd|secret|cookie|bearer|auth|token|credential|"
    r"session|private[_-]?key|signing[_-]?key|encryption[_-]?key|"
    # P24-AUTO-AGENT: ssh/pgp/gpg key names rode along like the
    # signing/encryption names did before P23.
    r"master[_-]?key|ssh[_-]?key|pgp[_-]?key|gpg[_-]?key|"
    # P25-AUTO-AGENT: a webhook URL IS the credential (anyone
    # holding it can post as the owner), and a DSN / connection
    # string carries its password inside an innocent-looking
    # value. Both blank whole, named in ``scrubbed`` for refill.
    r"webhook|dsn|connection[_-]?string|"
    # P26-AUTO-AGENT: passphrase/pwd/totp and wallet seed names
    # carried credentials under no recognised secret word.
    r"passphrase|pwd|totp|mnemonic|seed[_-]?phrase|"
    # P27-AUTO-AGENT: jwt/signature/salt/keystore and credential-
    # carrying database URLs rode along under no recognised word.
    r"jwt|signature|salt|keystore|"
    # P28-AUTO-AGENT: licence/activation keys and payment-card
    # names carried credentials under no recognised secret word
    # (sort_key/cache_key stay readable — only the credential
    # compounds match).
    r"license[_-]?key|activation[_-]?key|product[_-]?key|"
    # P31-AUTO-AGENT: access/consumer/hmac keys (the labelled-text
    # form knew access_key since P27; the key name did not),
    # one-time/recovery codes, and bank account identifiers rode
    # along like the card names did before P28. sort_key and
    # status_code stay readable — only the credential compounds
    # match.
    r"access[_-]?key|consumer[_-]?key|hmac[_-]?key|"
    r"(?:verification|recovery|backup|security)[_-]?code|"
    r"one[_-]?time[_-]?(?:code|password)|"
    # P32-AUTO-AGENT: passcode / MFA / pairing / access codes and
    # recovery phrases carried credentials under no recognised
    # word, and a bare csrf/xsrf value is a token (only the
    # csrf_token compound matched, via "token"). sort_key and
    # status_code stay readable — only credential compounds match.
    r"pass[_-]?code|(?:mfa|two[_-]?factor|2fa)[_-]?code|"
    r"pairing[_-]?code|access[_-]?code|"
    r"(?:recovery|backup)[_-]?phrase|"
    r"(?<![A-Za-z])(?:csrf|xsrf)(?![A-Za-z])|"
    r"account[_-]?(?:number|no)|routing[_-]?(?:number|no)|"
    r"sort[_-]?code|(?<![A-Za-z])iban(?![A-Za-z])|"
    r"card[_-]?(?:number|no)|(?<![A-Za-z])(?:cvv|cvc)(?![A-Za-z])|"
    r"(?:database|redis|mongodb|postgres|mysql|amqp)[_-]?url|"
    # FIX33-BACKEND: credential-link names the approval tray
    # already knew (signed_url/magic_link/seed/service_account_
    # key) rode through the bundle/history key check, plus
    # db_pass, vendor/merchant/salt/root keys, keypair/passkey/
    # kubeconfig/pepper, puk and smtp/ftp URLs. sort_key,
    # cache_key, primary_key and identifiers stay readable.
    r"(?:signed|presigned|share|download|reset|verify|invite|"
    r"login|auth|magic|private|secret|temporary|temp)"
    r"[_-]?(?:url|link|uri)|ssh[_-]?url|"
    r"(?:service|storage)[_-]?account[_-]?key|"
    r"(?:auth|merchant|salt|checksum|root|biometric|fingerprint|"
    r"hardware|fido|stripe|sendgrid|cosmos|gcp|azure)[_-]?key|"
    r"key[_-]?pair|passkey|kubeconfig|pepper|pattern[_-]?lock|"
    r"yubikey|webauthn[_-]?key|authenticator[_-]?key|"
    r"(?<![A-Za-z])puk(?![A-Za-z])|connection[_-]?uri|"
    r"mongodb[_-]?uri|(?:smtp|ftp)[_-]?url|"
    r"access[_-]?key[_-]?id|"
    r"[a-z][a-z0-9]*[_-]pass\d*(?![A-Za-z_-])|"
    r"(?:recovery|backup|master|wallet)[_-]?seed|"
    r"(?<![A-Za-z])seed(?![A-Za-z])|"
    # FIX34-BACKEND: credit_card/ssn/aadhaar/pan/passport and
    # unlock/door/pin *_code names the tray already knew rode
    # through the bundle/history key check, plus swift_code,
    # xprv, wifi_psk/pre_shared_key and vendor/tls/vault *_key
    # compounds. sort_key/status_code stay readable.
    r"credit[_-]?card|debit[_-]?card|swift[_-]?code|"
    r"(?<![A-Za-z])(?:ssn|aadhaar|xprv)(?![A-Za-z])|"
    r"pan[_-]?number|passport[_-]?number|"
    r"(?:pin|unlock|door|gate|safe|lock|alarm|garage|locker|"
    r"vault|keypad)[_-]code|wifi[_-]?psk|"
    r"pre[_-]?shared[_-]?key|"
    r"(?:firebase|supabase|restricted|wep|vpn|wireguard|"
    r"openvpn|cert|tls|ssl|decryption|vault|kms|data|saml|cd|"
    r"steam)[_-]?key|"
    # FIX35-BACKEND: reset_code/cvv2/card_expiry/bank_account/
    # ifsc/bic/routing codes, wifi/account/service/consumer/
    # client/app/vendor *_key, jdbc/mariadb URLs, conn_str and
    # identity labels the tray/text scrubbers know rode through
    # the bundle/history key check. sort_key/status_code and
    # account_id stay readable.
    r"reset[_-]?code|(?<![A-Za-z])(?:cvv2|cvc2)(?![A-Za-z])|"
    r"card[_-]?expiry|bank[_-]?account|"
    r"(?:ifsc|bic|routing)[_-]?code|"
    r"(?:wifi|account|service|consumer|client|app|application|"
    r"developer|partner|vendor|terminal|pos|storage|twilio|"
    r"mailgun|razorpay|backup|recovery)[_-]?key|"
    r"(?:jdbc|mariadb|postgresql)[_-]?(?:url|uri)|"
    r"conn[_-]?str|gcp[_-]?service[_-]?account|"
    r"voter[_-]?id|driving[_-]?licen[cs]e|"
    r"licen[cs]e[_-]?number|ration[_-]?card|tax[_-]?id|"
    r"(?<![A-Za-z])gstin(?![A-Za-z])|pan[_-]?card|"
    r"aadha+r[_-]?number|uid[_-]?number|"
    r"date[_-]?of[_-]?birth|(?<![A-Za-z])dob(?![A-Za-z])|"
    # FIX36-BACKEND: vendor *_key, puk/confirmation/invite/
    # login/signin/one-time codes, plural backup/recovery
    # codes, mongo/ldap URLs, mnemonic phrase and identity
    # labels the tray/text scrubbers know rode through the
    # bundle/history key check. sort_key/status_code stay
    # readable.
    r"(?:paypal|mailchimp|gemini|grok|deepseek|provisioning|"
    r"enrollment)[_-]?key|"
    r"(?:puk|confirmation|invite|login|signin|one[_-]?time)"
    r"[_-]?code|(?:backup|recovery)[_-]?codes|"
    r"(?:mongo|ldap)[_-]?(?:url|uri)|mnemonic[_-]?phrase|"
    r"ssn[_-]?number|social[_-]?security(?:[_-]?number)?|"
    r"aadha+r[_-]?card|iban[_-]?number|card[_-]?cvv|"
    r"national[_-]?id|gst[_-]?number|bank[_-]?ifsc|"
    r"(?<![A-Za-z])ifsc(?![A-Za-z])|security[_-]?answer|"
    r"(?:mother[_-]?)?maiden[_-]?name|credentials?[_-]?file|"
    r"aws[_-]?credentials|gift[_-]?card|serial[_-]?key|"
    r"certificate[_-]?key|key[_-]?file|security[_-]?question|"
    # FIX37-BACKEND: mnemonic_words/*_seed, otp_value/
    # authenticator_code, safe_combination, oauth/grant/device/
    # user/sms/whatsapp/telegram/signal codes, api_credentials,
    # hint/recovery answers, bank_account_number/acct_number/
    # passport_no/voter_card/birth_date, conn_string/db_url and
    # wrapping/emergency/registration/vendor *_key rode through
    # the bundle/history key check. sort_key/status_code stay.
    r"mnemonic[_-]?words|(?:signing|encryption|ledger|trezor|"
    r"bip39)[_-]?seed|seed[_-]?backup|otp[_-]?value|"
    r"authenticator[_-]?code|safe[_-]?combination|"
    r"combination[_-]?code|"
    r"(?:oauth|authorization|grant|device|user|sms|whatsapp|"
    r"telegram|signal)[_-]?code|api[_-]?credentials|"
    r"secret[_-]?question|hint[_-]?answer|recovery[_-]?answer|"
    r"bank[_-]?account[_-]?number|acct[_-]?number|"
    r"passport[_-]?no|voter[_-]?card|birth[_-]?date|"
    r"conn[_-]?string|db[_-]?(?:url|uri)|"
    r"(?:wrapping|emergency|registration|cloudflare|heroku|"
    r"render)[_-]?key|key[_-]?material|paper[_-]?key|"
    # FIX38-BACKEND: passphrase_hint, drivers-licence/dl/vat/
    # ein/tax-id numbers, cvv_number/mpin, biometric/
    # fingerprint/face templates, voice_print, retina_scan and
    # kerberos_keytab rode through the bundle/history key check
    # (passport_no/card_cvv were known). sort_key/status_code
    # stay readable.
    r"passphrase[_-]?hint|drivers?[_-]?licen[cs]e|"
    r"dl[_-]?number|vat[_-]?number|ein[_-]?number|"
    r"tax[_-]?id[_-]?number|cvv[_-]?number|mpin|"
    r"(?:biometric|fingerprint|face)[_-]?template|"
    r"voice[_-]?print|retina[_-]?scan|kerberos[_-]?keytab|"
    r"private[_-]?value|"
    # FIX39-BACKEND: *_no identity/financial numbers, cvv/cvc
    # codes, secret-question answer, cookie_id, biometric
    # identifiers, medical/insurance/policy/imei/sim numbers,
    # subscription_key, bare passport and psk rode through the
    # bundle/history key check. account_id/policy_id stay.
    r"aadha+r[_-]?no|pan[_-]?no|ssn[_-]?no|"
    r"social[_-]?security[_-]?no|bank[_-]?account[_-]?no|"
    r"account[_-]?no|routing[_-]?no|iban[_-]?no|"
    r"ration[_-]?card[_-]?no|driving[_-]?licen[cs]e[_-]?no|"
    r"medical[_-]?record[_-]?no|insurance[_-]?no|"
    r"policy[_-]?no|imei[_-]?no|sim[_-]?no|"
    r"cvv[_-]?code|cvc[_-]?code|"
    r"secret[_-]?question[_-]?answer|cookie[_-]?id|"
    r"fingerprint[_-]?id|face[_-]?id[_-]?data|"
    r"iris[_-]?scan|palm[_-]?print|biometric[_-]?data|"
    r"health[_-]?id|subscription[_-]?key|"
    r"(?<![A-Za-z])(?:passport|psk)(?![A-Za-z])|"
    # FIX40-BACKEND: *_number identity/financial compounds,
    # gift/redeem codes, backup/challenge answers, biometric
    # hash/embedding/data, health/insurance cards, workspace/
    # project/team/user/customer/seller/buyer/admin/tenant
    # keys, coin seeds and beneficiary/wallet addresses rode
    # through the bundle/history key check. Order/invoice/
    # ticket numbers and account_id/policy_id stay readable.
    r"ration[_-]?card[_-]?number|"
    r"driving[_-]?licen[cs]e[_-]?number|"
    r"medical[_-]?record[_-]?number|insurance[_-]?number|"
    r"policy[_-]?number|imei[_-]?number|sim[_-]?number|"
    r"(?:credit|debit)[_-]?card[_-]?number|"
    r"voter(?:[_-]?id)?[_-]?number|"
    r"(?:epf|uan|pf|esi|tan|cin|din|transit|aba|cheque|"
    r"check|loan|mortgage|pension|atm|pin|otp|mpin|cvc|gstin|totp)"
    r"[_-]?number|(?:beneficiary|sender|receiver)[_-]?account|"
    r"(?:wallet|bitcoin|ethereum)[_-]?address|"
    r"(?:gift|redeem|redemption)[_-]?code|"
    r"(?:backup|challenge)[_-]?answer|"
    r"fingerprint[_-]?hash|(?:face|voice)[_-]?embedding|"
    r"(?:iris|palm|gait|dna|genome)[_-]?data|"
    r"(?:health|insurance)[_-]?card|"
    r"(?:workspace|project|organization|organisation|team|"
    r"user|customer|seller|buyer|admin|tenant)[_-]?key|"
    r"(?:bitcoin|ethereum|solana)[_-]?seed|psk[_-]?value|"
    # FIX41-C: session/hash/fingerprint/device/vehicle
    # compounds rode through the bundle/history key check
    # (their text forms are scrubbed by FIX41-C).
    # order_id/customer_id stay readable.
    r"(?:user|auth|login|admin|account)[_-]?session|"
    r"(?:api|session|face|voice|biometric|device)[_-]?hash|"
    r"(?:device|browser|canvas)[_-]?fingerprint|"
    r"(?<![A-Za-z])(?:imei|imsi)(?![A-Za-z])|"
    r"mac[_-]?address|device[_-]?serial|"
    r"(?:vin|chassis|engine|vehicle)[_-]?number|"
    r"licen[cs]e[_-]?plate|"
    # FIX42-C: cert_pem/private_pem rode through the bundle
    # key check (the tray/undo pem segment knew them).
    r"(?<![A-Za-z])pem(?![A-Za-z])|"
    # FIX43-B: provisioning_uri, service_role/server *_key,
    # *_pat, scratch/activation codes, (client_)assertion,
    # saml_response, recovery_words and database_pass rode
    # through the bundle/history key check.
    r"provisioning[_-]?uri|(?:service[_-]?role|server|consumer|"
    r"client|storage|merchant|decryption|vault)[_-]?key|"
    r"[A-Za-z][A-Za-z0-9]{0,20}[_-]pat|scratch[_-]?codes?|"
    r"activation[_-]?code|(?:client[_-]?)?assertion|"
    r"saml[_-]?response|recovery[_-]?words|"
    r"(?:database|db|user|admin|login|account|wifi)[_-]?pass|"
    r"entry[_-]?code|atm[_-]?code|(?<![A-Za-z])(?:tpin|epin)(?![A-Za-z])|code[_-]?verifier|serial[_-]?number|(?<![A-Za-z])iccid(?![A-Za-z])|claim[_-]?number|(?:patient|medical)[_-]?id|(?:face|touch|biometric)[_-]?id|screen[_-]?lock|"
    # FIX44-B: fingerprint/medical_record/face_template/
    # vehicle_number/credit_card/door codes/magic_link/
    # tax_id/vat_number/security_question/deploy/anon/
    # payment keys/bare pat/signing_certificate parity.
    r"fingerprint|medical[_-]?record|pem[_-]?file|"
    r"iccid[_-]?number|face[_-]?template|vehicle[_-]?number|"
    r"(?:credit|debit)[_-]?card|"
    r"(?:gate|safe|vault|alarm|garage|access|security|"
    r"confirmation|invite|coupon|voucher|one[_-]?time|"
    r"backup)[_-]?code|magic[_-]?link|tax[_-]?id|"
    r"vat[_-]?number|security[_-]?question|"
    r"gcp[_-]?service[_-]?account|amqp[_-]?url|"
    r"(?:deploy|anon|payment)[_-]?key|"
    r"(?<![A-Za-z])pat(?![A-Za-z])|signing[_-]?certificate|"
    r"saml[_-]?assertion|bluetooth[_-]?key|"
    r"driver[_-]?licen[cs]e|ration[_-]?card|cin[_-]?number|"
    r"bitcoin[_-]?address|presigned[_-]?url|signed[_-]?url|"
    r"login[_-]?code|2fa[_-]?code|two[_-]?factor[_-]?code|"
    # FIX46-B: bare aadhar/biometric/voiceprint/
    # social_security parity with text/replay.
    r"aadhar|biometric|voice[_-]?print|social[_-]?security|"
    r"(?<![a-z])pan(?![a-z])|licen[cs]e|upi(?:[_-]?id)?|retina|"
    # FIX48-B: iris/tan/uan/esic/pf/blood-group parity.
    r"iris|(?<![a-z])(?:tan|uan|esic)(?![a-z])|"
    r"pf[_-]?number|blood[_-]?group|"
    # FIX49-B: bare epf/pf/gst/din/voter and
    # registration_number/chassis/device_id/ip_address parity.
    r"(?<![a-z])(?:epf|pf|gst|din|voter)(?![a-z])|"
    r"registration[_-]?number|chassis|device[_-]?id|"
    r"ip[_-]?address|"
    # FIX50-B: vin/mac/pran/abha/tin/voice_id parity.
    r"(?<![a-z])(?:vin|mac|pran|abha|tin)(?![a-z])|"
    r"pran[_-]?number|abha[_-]?number|tin[_-]?number|"
    r"voice[_-]?id|"
    r"sessionid|idempotency[_-]?key|"
    r"(?<![a-z])(?:cin|dna)(?![a-z])|health[_-]?record|"
    r"diagnosis|prescription|"
    r"(?<![A-Za-z])(?:pin|otp)(?![A-Za-z]))",
    re.IGNORECASE)
# P24-AUTO-AGENT: a numeric value under a secret name is still a
# secret (pin: 123456, api_key: 12345678) — but a count/limit that
# merely mentions tokens (token_count, max_tokens) is bookkeeping,
# not a credential, and stays readable.
_BENIGN_NUMERIC_SUFFIX_RE = re.compile(
    r"(?i)(?:^|[_-])(?:count|counts|limit|limits|usage|max|min|"
    r"length|size|ttl|tokens|budget|total)$")


def _is_numeric_secret(key: Any, item: Any) -> bool:
    return (isinstance(item, (int, float))
            and not isinstance(item, bool)
            and bool(_SECRET_KEY_RE.search(str(key)))
            and not _BENIGN_NUMERIC_SUFFIX_RE.search(str(key)))
# Literal credentials hide inside plain strings too (P10-STRESS): a
# URL query (?api_key=...), a header line in a list ("Authorization:
# Bearer ..."), a JSON body ("password": "..."). Template references
# {{...}} are not secrets and survive; only the literal value goes.
_SECRET_IN_TEXT_RES = (
    # P13-STRESS: (?<![A-Za-z]) not \b — client_secret=/my_token=
    # never matched after "_"; Cookie headers added.
    re.compile(r"(?i)(?<![A-Za-z])(api[_-]?key|access[_-]?token|"
               r"refresh[_-]?token|password|passwd|secret|token|auth|"
               # P25-AUTO-AGENT: sessionid=… / csrf_token=… in a
               # cookie string or form body rode along verbatim.
               # P26-AUTO-AGENT: the bare siblings rode along too —
               # session=, private_key=, passphrase=, pwd=, otp=,
               # csrf=/xsrf=, and cloud access-key names
               # (secret_access_key= matched no label: "secret" is
               # not followed by the separator there).
               r"credential|session(?:[_-]?id)?|"
               r"(?:csrf|xsrf)(?:[_-]?token)?|private[_-]?key|"
               r"passphrase|pwd|otp|secret[_-]?access[_-]?key|"
               # P27-AUTO-AGENT labelled siblings: jwt=,
               # signature=, salt=, and whole-value forms whose
               # value IS the credential (webhook=/dsn=/
               # connection_string=/database_url=).
               r"access[_-]?key|jwt|signature|salt|webhook|dsn|"
               # P28-AUTO-AGENT labelled siblings of the key names.
               r"license[_-]?key|activation[_-]?key|"
               # P31-AUTO-AGENT labelled siblings of the key names.
               r"consumer[_-]?key|hmac[_-]?key|"
               r"(?:verification|recovery|backup|security)[_-]?code|"
               # P32-AUTO-AGENT labelled siblings (see key names).
               r"pass[_-]?code|(?:mfa|two[_-]?factor|2fa)[_-]?code|"
               r"pairing[_-]?code|access[_-]?code|"
               r"account[_-]?(?:number|no)|iban|"
               r"card[_-]?(?:number|no)|cvv|cvc|"
               r"connection[_-]?string|"
               r"(?:database|redis|mongodb|postgres|mysql|amqp)"
               r"[_-]?url)"
               r"([\"']?\s*[=:]\s*[\"']?)([^\s\"',&}\]]+)"),
    # P25-AUTO-AGENT: signed-URL query secrets (?sig= / ?key= /
    # ?signature=) — the URL is the credential, like a webhook.
    re.compile(r"(?i)([?&](?:key|sig|signature))([=])"
               r"([^&\s\"',}\]]+)"),
    re.compile(r"(?i)\b(Bearer|Basic)\s+([A-Za-z0-9._~+/=-]{8,})"),
    # P26-AUTO-AGENT: CLI form (--token VALUE) and the equals form
    # (authorization=VALUE) matched no labelled pattern.
    re.compile(r"(?i)(--(?:token|password|passwd|api[-_]?key|secret|"
               r"auth|passphrase|pwd)\s+)(\S+)"),
    re.compile(r"(?i)(authorization\s*=\s*)([^\s\"\',}&]+)"),
    re.compile(r"(?i)(Authorization\s*:\s*)([^\s\"\',}]+"
               r"(?:\s+[^\s\"\',}]+)?)"),
    re.compile(r"(?i)\b(Cookie|Set-Cookie)(\s*:\s*)([^\n\r]+)"),
)
_PRIVATE_KEY_RE = re.compile(
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----"
    r"(?:.*?-----END [A-Z ]*PRIVATE KEY-----|.*\Z)", re.DOTALL)
_URL_USERINFO_RE = re.compile(r"(://[^\s/:@]+:)([^\s/@]+)(@)")
_TEMPLATE_REF_RE = re.compile(r"\{\{[^}]*\}\}")


def _scrub_secret_text(text: str) -> tuple[str, bool]:
    # FIX38-BACKEND: plain key names in a many-key payload paid
    # the full scrub each (approval-preview twin).
    from .response_events import _plain_ident_needs_no_scrub

    if _plain_ident_needs_no_scrub(text):
        return text, False
    scrubbed_any = False
    # Protect template references first: they are not secrets, and the
    # canonical redactor would otherwise eat {{input.key}} as a value.
    templates: list[str] = []

    def _protect(match: re.Match) -> str:
        templates.append(match.group(0))
        return f"\x00{len(templates) - 1}\x00"

    original = text
    text = _TEMPLATE_REF_RE.sub(_protect, text)
    if templates:
        # Suite Y1 perf: 10k template refs paid every secret pattern
        # over the placeholder text. If what remains outside the
        # templates has no secret shape, nothing can scrub.
        from .response_events import _no_secret_shape

        residual = re.sub(r"\x00\d+\x00", " ", text)
        if _no_secret_shape(residual):
            return original, False

    def _keep_template(match: re.Match) -> str:
        nonlocal scrubbed_any
        value = match.group(match.lastindex)
        if "\x00" in value:
            # Keep only when nothing literal-secret-shaped rides
            # alongside the template (Cookie: {{c}}; session=LEAK).
            residual = re.sub(r"\x00\d+\x00", "", value)
            residual = re.sub(r"(?i)\b(bearer|basic)\b", "", residual)
            if not re.search(r"[A-Za-z0-9._~+/=-]{8,}", residual):
                return match.group(0)
        scrubbed_any = True
        return match.group(0)[:match.start(match.lastindex)
                                - match.start()] + ""

    for pattern in _SECRET_IN_TEXT_RES:
        text = pattern.sub(_keep_template, text)

    def _userinfo(match: re.Match) -> str:
        nonlocal scrubbed_any
        if match.group(2).startswith("\x00"):
            return match.group(0)
        scrubbed_any = True
        return match.group(1) + match.group(3)

    text = _URL_USERINFO_RE.sub(_userinfo, text)
    if _PRIVATE_KEY_RE.search(text):
        scrubbed_any = True
        text = _PRIVATE_KEY_RE.sub("[private key removed]", text)
    # Bare provider-key shapes via the canonical redactor set.
    from .response_events import redact_secrets  # noqa: PLC0415 — canonical set, lazy

    redacted = redact_secrets(text)
    if redacted != text:
        scrubbed_any = True
        text = redacted
    if templates:
        # P25-PERF: one pass, not one full-text replace per template
        # (10,000 refs took 2.13 s CPU). A placeholder naming no
        # template is left as written; a template whose own text
        # contains a placeholder is restored verbatim, not expanded.
        def _restore(match: re.Match) -> str:
            index = int(match.group(1))
            return (templates[index] if index < len(templates)
                    else match.group(0))

        text = re.sub(r"\x00(\d+)\x00", _restore, text)
    return text, scrubbed_any


def _scrub_secrets(value: Any, path: str, scrubbed: list[str],
                   _depth: int = 0) -> Any:
    # FIX35-BACKEND: cyclic/deep bundle values crashed export
    # with RecursionError (history twin above).
    if _depth > 64:
        scrubbed.append(path)
        return ""
    if isinstance(value, dict):
        out = {}
        for key, item in value.items():
            # P24-AUTO-AGENT: a secret used as a dict KEY rode along
            # verbatim (and into the scrubbed-path list). Scrub the
            # key text first; paths are built from the cleaned key.
            scrubbed_key, key_changed = _scrub_secret_text(str(key))
            clean_key = scrubbed_key if key_changed else key
            if key_changed:
                scrubbed.append(f"{path}.<key>" if path else "<key>")
            child = f"{path}.{clean_key}" if path else clean_key
            if _SECRET_KEY_RE.search(str(key)) and isinstance(item, str) \
                    and item.strip() and "{{" not in item:
                out[clean_key] = ""
                scrubbed.append(child)
            elif _is_numeric_secret(key, item):
                # P24-AUTO-AGENT: pin/otp/api_key as a NUMBER was
                # not a string, so it was never blanked.
                out[clean_key] = ""
                scrubbed.append(child)
            elif _SECRET_KEY_RE.search(str(key)) \
                    and isinstance(item, (dict, list, tuple, set, frozenset)) and item:
                # P23-AUTO-AGENT: a nested credential object
                # (credentials: {pass: …}) recursed past the check —
                # "pass" matches no secret name — and rode along.
                # The whole object goes; the importer refills it.
                out[clean_key] = {} if isinstance(item, dict) else []
                scrubbed.append(child)
            else:
                out[clean_key] = _scrub_secrets(item, child, scrubbed,
                                                _depth + 1)
        return out
    if isinstance(value, (list, tuple, set, frozenset)):
        # P26-AUTO-AGENT: tuple/set values fell through unscrubbed
        # (history learned this in P24; the bundle had not). They
        # become lists, which is also what JSON would make of them.
        return [_scrub_secrets(item, f"{path}[{i}]", scrubbed,
                               _depth + 1)
                for i, item in enumerate(value)]
    if isinstance(value, (bytes, bytearray)):
        # Raw bytes are never readable bundle material.
        if value:
            scrubbed.append(path)
        return f"[{len(value)} bytes]"
    if isinstance(value, str) and value.strip():
        cleaned, changed = _scrub_secret_text(value)
        if changed:
            scrubbed.append(path)
            return cleaned
    return value


def _redact_for_history(value: Any, _depth: int = 0,
                        _memo: dict | None = None) -> Any:
    """Copy of a value safe to persist in run history (P11-AUTO-AGENT).

    Secret-named keys (any depth) become "[redacted]"; secret-bearing
    strings (Authorization/Bearer/api_key=...) are scrubbed in place.
    Ordinary values pass through unchanged so history stays useful.
    Execution never sees this copy.
    """
    # FIX35-BACKEND: a cyclic or very deep run value crashed
    # history/export with RecursionError (the approval preview
    # already depth-caps). Past the cap, withhold whole.
    if _depth > 64:
        return "[redacted]"
    # FIX37-BACKEND: shared sub-structure re-scrubbed
    # exponentially (undo-journal twin); memoise completed
    # containers by identity+depth.
    if _memo is None:
        _memo = {}
    _memo_key = None
    if isinstance(value, (dict, list, tuple, set, frozenset)):
        _memo_key = (id(value), _depth)
        if _memo_key in _memo:
            return _memo[_memo_key]
    if isinstance(value, dict):
        out = {}
        for key, item in value.items():
            # P24-AUTO-AGENT: dict keys are history text too — a
            # secret used as a key leaked verbatim (the approval
            # tray learned this in P23; history had not).
            scrubbed_key, key_changed = _scrub_secret_text(str(key))
            clean_key = scrubbed_key if key_changed else key
            if _SECRET_KEY_RE.search(str(key)) and (
                    (isinstance(item, str) and item.strip())
                    or _is_numeric_secret(key, item)
                    # P23-AUTO-AGENT: nested credential objects
                    # redact whole, like the bundle scrub.
                    or (isinstance(item, (dict, list, tuple, set, frozenset)) and item)):
                out[clean_key] = "[redacted]"
            else:
                out[clean_key] = _redact_for_history(
                    item, _depth + 1, _memo)
        if _memo_key is not None:
            _memo[_memo_key] = out
        return out
    if isinstance(value, (list, tuple, set, frozenset)):
        out_list = [_redact_for_history(item, _depth + 1, _memo)
                    for item in value]
        if _memo_key is not None:
            _memo[_memo_key] = out_list
        return out_list
    if isinstance(value, (bytes, bytearray)):
        return f"[{len(value)} bytes]"
    if isinstance(value, str) and value.strip():
        return _scrub_secret_text(value)[0]
    return value


def scrub_for_export(value: Any) -> Any:
    """Copy of a run-export document safe to hand to someone else.

    P24-AUTO-AGENT: the run export carried the raw definition, raw
    run input/output and raw event details — literal step secrets
    included — while the workflow bundle scrubbed them. The export
    is evidence for another person, so it gets the same history
    redaction; the owner's own run view stays untouched.
    """
    return _redact_for_history(value)


def workflow_bundle(name: str, definition: dict) -> dict:
    """Shareable bundle; owner/webhook secrets never ride along.

    P10-AUTO: literal credential values inside step configs are
    blanked and named in ``scrubbed`` so the sharer knows what the
    importer must fill in again. The checksum covers the scrubbed
    core, so a tampered bundle still fails import.
    """
    scrubbed: list[str] = []
    clean = _scrub_secrets(definition, "definition", scrubbed)
    # P24-AUTO-AGENT: the workflow NAME is part of the bundle too —
    # "deploy sk-…" rode along while the readme claimed no secrets.
    clean_name, name_changed = _scrub_secret_text(str(name))
    if name_changed:
        scrubbed.append("name")
    core = {"name": clean_name, "definition": clean}
    checksum = hashlib.sha256(
        json.dumps(core, sort_keys=True).encode()).hexdigest()
    return {"format": BUNDLE_FORMAT, "version": 1, **core,
            "checksum": checksum, "scrubbed": scrubbed,
            "readme": "Import in Sangam: Workflows -> Import bundle. "
                      "Runs manually and starts paused; no keys or "
                      "secrets are included."}


def parse_workflow_bundle(bundle: object) -> tuple[str, dict]:
    """Parse an exported bundle OR plain automation JSON (P10-AUTO).

    Accepted shapes: a Sangam bundle (checksum verified when
    present), ``{"name": ..., "definition": {...}}``, or a raw
    definition ``{"nodes": [...], "edges": [...]}`` — the JSON a
    person hand-wrote or copied from the canvas. Every shape goes
    through the same validation as a hand-built flow, and the route
    creates it paused/manual: importing never activates anything.
    """
    if not isinstance(bundle, dict):
        raise WorkflowError("That file could not be read as a workflow. Choose a workflow file exported from Sangam.")
    if bundle.get("format") not in (None, BUNDLE_FORMAT):
        raise WorkflowError("That file is not a Sangam workflow. Choose a workflow file exported from Sangam.")
    if isinstance(bundle.get("nodes"), list):
        definition = bundle
        name = "Imported automation"
    else:
        definition = bundle.get("definition")
        name = " ".join(str(bundle.get("name") or "").split())[:200]
    if not isinstance(definition, dict):
        raise WorkflowError("That workflow file is missing its steps, so there is nothing to import.")
    if not name:
        name = "Imported automation"
    try:
        encoded = json.dumps(definition, sort_keys=True)
    except (ValueError, RecursionError) as exc:  # P12-STRESS: deep nesting
        raise WorkflowError("That workflow file is nested too deeply to import safely.") from exc
    if len(encoded) > 2_000_000:
        raise WorkflowError(
            "That workflow file is too large to import. Split "
            "the workflow into smaller ones and import those.")
    checksum = bundle.get("checksum")
    if checksum and bundle.get("format") == BUNDLE_FORMAT:
        core = {"name": bundle.get("name"), "definition": definition}
        actual = hashlib.sha256(
            json.dumps(core, sort_keys=True).encode()).hexdigest()
        if actual != checksum:
            raise WorkflowError("That workflow file looks changed or damaged since it was exported, so it was not imported.")
    validate_definition(definition)
    return name, definition


# P41-PERF: WorkflowVersion lives in backend.workflow_models (light
# table module); re-exported here so importers are unchanged.
from .workflow_models import WorkflowVersion  # noqa: F401,E402
from .workflow_models import _version_id  # noqa: F401,E402 — historical name
