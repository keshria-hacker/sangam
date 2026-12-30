"""
Agent engine — autonomous tool-using loop (the worktree sandbox-style, Sangam-native).

Generalized loop used by:
- Code Agent tab (`/api/code-agent/run`): code tools + CODE_AGENT_SYSTEM
- Chat Agent mode (`/api/agent/run`): user-selected tools + CHAT_AGENT_SYSTEM

The loop: plan → tool call → observe → answer, with max steps, stop support,
and per-step SSE streaming. All LLM calls go through Sangam's provider stack
(DB-encrypted keys, resolved per provider) — never bare litellm.

Deep-read Wave 1 (agent core) changes in this module:

* Tool arguments are parsed strictly: unparseable (possibly truncated)
  arguments FAIL the call — they never degrade to ``{}`` and execute.
  A ``length`` finish reason fails every tool call in that message.
* Every tool call passes the pi-style hook layer (``hooks.py``) via the
  tool executor, and the ECC risk-tier policy (``permission_policy.py``)
  in front of the approval gate: a blacklisted call is denied even
  under the ``automatic`` approval policy, with the rule cited.
* Approvals are durable: a DB row (``hooks.AgentApproval``) records
  pending/approved/denied/timeout/cancelled with a reason. ``timeout`` and
  ``denied`` are distinct — a timeout is reported as a timeout, not a
  refusal. The in-memory gate (``_approval_gates``) is kept only as the
  live wait mechanism for the existing ``/agent/approve`` endpoint.
* Cost is real: per-response ``usage`` from LiteLLM is accumulated in
  :class:`CostMeter`. When a provider returns no usage, usage is
  recorded as unknown (never a fabricated estimate) and logged as such.
  A USD budget can only be enforced when usage is known and a price is
  configured; otherwise the run logs that the budget is unenforceable.
* Loop detection (ECC, 5 identical consecutive calls) stops the run
  and asks the user instead of burning iterations on retries.
* At a successful stop, the ECC Stop hook runs report-only batch
  checks over files the run touched; failures are reported, never
  auto-fixed.
* Phase 3 P3-15 (learnings): learnings from earlier sessions are
  injected into the system prompt at loop start; after each successful
  file edit a ``blast_radius`` step lists what depends on the edited
  file (cached code graph only); before finalisation the deterministic
  decision check runs over the touched files — a conflict holds the
  run (``decision_conflict`` + error, no final answer) until an
  override is recorded.
"""
from __future__ import annotations

import asyncio
import json
import logging
import math
import re
import uuid
from dataclasses import dataclass, field
from typing import Any

from anyio import move_on_after

from backend.agent_runtime import ponytail

from .agent_runtime.behaviour_contract import BEHAVIOUR_CONTRACT
from .agent_runtime.lifecycle import AUDIT_SYSTEM, REUSE_FIRST, REVIEW_SYSTEM
from .hooks import transition_approval_row
from .plan_annotation import apply_annotations, parse_plan_steps
from .resource_limits import truncate_tool_result
from .run_history import plain_run_error, redact_secret_write_content
from .run_board import (
    EDITED_PREFIX,
    gate_reason,
    record_stage_gate_row,
    wait_for_stage_gate,
)
from .test_gate import (
    discover_test_command,
    format_fix_task,
    run_test_command,
    test_gate_content,
    test_gate_status,
    test_gate_tool_args,
)
from .typed_decisions import (
    consult_destructive_command_decision,
    decision_summary_text,
)

logger = logging.getLogger(__name__)


def _skill_field(skill: Any, field_name: str, default: Any = "") -> Any:
    if isinstance(skill, dict):
        return skill.get(field_name, default)
    return getattr(skill, field_name, default)


def match_skills(task: str, skills: Any, max_skills: int = 5) -> list[Any]:
    """Batch 5: deterministic skill matching for in-chat auto-invocation.

    No model call. Scores task text against declared trigger phrases
    (+10 per phrase present), skill-name words (+5), tags (+3), and
    description words (+1 each, words >= 4 chars). Skills scoring >= 5
    fire, best first. Accepts registry SkillDefinition objects or plain
    dicts (tests pass mocked dicts). USER-only skills never auto-fire.
    """
    text = (task or "").lower()
    words = set(re.findall(r"[a-z0-9]+", text))
    scored: list[tuple[int, Any]] = []
    for skill in skills or []:
        inv = str(_skill_field(skill, "invocation", "both"))
        inv = inv.rsplit(".", 1)[-1].lower()  # InvocationType.AUTO -> auto
        if inv == "user":
            continue
        score = 0
        for trigger in _skill_field(skill, "triggers", []) or []:
            if str(trigger).lower() in text:
                score += 10
        name = str(_skill_field(skill, "name", ""))
        for word in re.findall(r"[a-z0-9]+", name.lower()):
            if word in words:
                score += 5
        for tag in _skill_field(skill, "tags", []) or []:
            tag_text = str(tag).lower()
            if tag_text in words or tag_text in text:
                score += 3
        desc_words = {w for w in re.findall(r"[a-z0-9]+", str(_skill_field(skill, "description", "")).lower()) if len(w) >= 4}
        score += len(desc_words & words)
        if score >= 5:
            scored.append((score, skill))
    scored.sort(key=lambda item: -item[0])
    return [skill for _, skill in scored[:max_skills]]

CODE_AGENT_SYSTEM = """You are Sangam's Code Agent, an autonomous software engineering agent.
You work in a loop: inspect the workspace, plan, act with tools, observe results, iterate.

Rules:
1. Always inspect before acting — list files and read relevant code first.
2. Make small, verifiable changes. Run tests or builds after edits.
3. If a command fails, read the error and fix the cause — don't repeat blindly.
4. Never delete files unless the task explicitly asks.
5. When done, summarize what changed and how it was verified.
6. If blocked (missing credentials, ambiguous requirements), explain clearly and stop.
"""

# Phase 3 P3-4: the reuse-first ladder is part of the code agent's
# standing instructions (chat turns keep the plain CHAT_AGENT_SYSTEM).
CODE_AGENT_SYSTEM += "\n" + REUSE_FIRST + "\n"

# Phase 3 P3-60: the behaviour contract is part of the code agent's
# standing instructions too (same pattern as P3-4 — chat turns keep
# the plain CHAT_AGENT_SYSTEM, so no contract step is recorded there).
CODE_AGENT_SYSTEM += "\n" + BEHAVIOUR_CONTRACT + "\n"

CHAT_AGENT_SYSTEM = """You are Sangam's Agent, a helpful assistant that can use tools.
You work in a loop: think, call tools, observe results, then answer.

Rules:
1. Use tools when they help (search the web for current info, read files, run code).
2. Don't call tools for things you already know or that don't need them.
3. After gathering what you need, give a clear, direct answer.
4. If a tool fails, try a different approach or explain the limitation.
5. You can perform Sangam features live (calendar, notes, documents,
   diagrams, automations, memory, life entries, publish, voice...).
   Writes ask the user first. If you cannot call tools natively,
   emit a fenced sangam-tool JSON block:
   {"tool": "<name>", "arguments": {...}} and Sangam will run it.
"""

# P19-PLAN: chat Agent "Plan first". The planning call is offered NO
# tools at all, so nothing can run — read or write — before the user
# approves the steps. A standalone prompt (not CHAT_AGENT_SYSTEM,
# which teaches the sangam-tool fallback directive) keeps a weak
# model from trying to act instead of planning.
CHAT_PLAN_FIRST_SYSTEM = """You are Sangam's Agent, planning before acting.
The user asked you to show a plan first and approve it before anything
is done. You have no tools in this step and must not try to do the
task yet.

Reply with a short introduction, then a '## Plan' heading followed by
the steps as a numbered list, one step per line, each step a single
concrete action in plain language. Keep it to at most 10 steps. The
user will review, edit, add notes to, or skip individual steps before
you start."""

CODE_AGENT_TOOLS = ["list_files", "read_file", "write_file", "edit_file",
                    "run_bash", "execute_code", "web_search", "code_map",
                    "git_status", "git_diff", "git_log", "git_commit",
                    "ask_user", "wait_timer"]

# P8-CODE-1 Plan mode: read-only tools only — write/bash/execute/commit
# are not offered at all, so the turn contract refuses them even if the
# model invents the call. Ask = default approvals; Bypass = automatic
# approvals with blacklist/shell-block/stored-deny still denying.
PLAN_MODE_TOOLS = ["list_files", "read_file", "web_search", "code_map",
                   "git_status", "git_diff", "git_log"]
PERMISSION_MODES = ("ask", "plan", "accept-edits", "auto", "bypass")

CHAT_AGENT_TOOLS = ["web_search", "read_file", "list_files", "execute_code",
                    # RY-F: agent mode can create/edit workspace files
                    # like chat/code (ask-tier approval + undo journal
                    # already gate both); shell/git stay code-only.
                    "write_file", "edit_file",
                    "code_map", "render_motion_scene",
                    "ask_user", "wait_timer", "diary_write",
                    "calendar_list_events", "calendar_create_event",
                    "calendar_update_event", "calendar_delete_event",  # P7-8
                    "email_list_messages", "email_read_message",
                    "email_create_draft",  # P7-9 (no send tool, by design)
                    # P9-AGENT-LIVE: every feature area, live via tools
                    # (writes ask-tier; see permission_policy).
                    "memory_recall", "memory_save", "knowledge_search",
                    "search_chats", "list_notes", "create_note",
                    "list_artifacts", "create_artifact",
                    "list_automations", "create_automation",
                    "list_life_entries", "add_life_entry", "budget_status",
                    "what_needs_me",  # P47-TELLING
                    "queue_for_night", "night_report",  # P48-NIGHT
                    # P50-JARVIS night queue + telling prefs.
                    "list_night_queue", "cancel_night_item",
                    "get_telling_preferences",
                    "set_telling_preferences",
                    "list_models_status", "list_connectors_status",
                    "list_agents_skills", "speak_text", "publish_artifact",
                    "list_eval_tasks", "create_eval_task",
                    # P10-AGENT: read/update/delete + projects/goals/tasks
                    # (deletes ask-tier + chat-approval-gated).
                    "get_artifact", "update_artifact", "delete_artifact",
                    "update_note", "delete_note",
                    "set_automation_enabled", "delete_automation",
                    # P51-JARVIS automation depth + extensions.
                    "update_automation", "run_automation_now",
                    "list_automation_runs", "list_extensions",
                    "delete_life_entry", "list_projects",
                    "create_project", "list_goals_tasks", "create_goal",
                    "create_task", "update_task_status",
                    # P47-WORKFLOW-AGENT workflow graph tools
                    "get_workflow", "create_workflow", "update_workflow",
                    "set_workflow_enabled", "delete_workflow",
                    "run_workflow", "test_workflow_node",
                    "edit_photo",  # P16-LEFTOVERS local photo edit
                    "extract_web_page",  # P17-EXTRACT read a web page
                    "everyday_tool",  # P17-CAPABILITY everyday tools
                    # P47-SURFACE-SETTINGS: agent mode can open and
                    # operate surfaces + settings/model too — no
                    # silent mode loss for the Jarvis core.
                    "open_surface", "list_surface_actions",
                    "get_setting", "set_setting", "switch_model",
                    # P48-UNDO journal tools in agent mode too.
                    "list_undoable", "undo_action",
                    # P48-DELEGATE: delegation in agent mode too.
                    "list_agents", "delegate_to_agent",
                    "get_delegation", "cancel_delegation",
                    # RAA-F: computer controller in agent mode too
                    # (handler approval floors apply in every mode).
                    "computer_screen", "computer_screenshot",
                    "computer_move", "computer_click",
                    "computer_scroll", "computer_drag",
                    "computer_type", "computer_keys",
                    "computer_open_app", "computer_focus_window",
                    "computer_stop"]


@dataclass
class AgentStep:
    kind: str  # 'thought' | 'tool_call' | 'tool_result' | 'answer' | 'done' | 'error' | 'approval_needed' | 'stage' | 'blast_radius' | 'decision_conflict' | 'review' | 'reuse_ladder' | 'decision' | 'test_gate'
    content: str
    tool_name: str = ""
    tool_args: dict = field(default_factory=dict)
    approval_id: str = ""
    # Phase 3 P3-4: lifecycle stage steps carry the stage id and its
    # status ('started' | 'completed' | 'skipped'); other kinds leave
    # both empty.
    stage: str = ""
    stage_status: str = ""
    # RZ-E: server-built write/edit preview on approval_needed
    # steps (bounded diff, secret excluded) so the run log shows
    # the real before/after before Allow/Deny.
    file_change: dict | None = None


def _tools_schema(names: list[str]) -> list[dict]:
    """OpenAI function entries for the named tools, in order.

    Phase 3 P3-21: thin delegate to the tool-registry seam
    (``agent_runtime.tool_registry.default_registry``) — the schema
    list is the registry's answer, not a second copy of it. Unknown
    names are skipped; the turn contract, not this list, is what
    refuses a call to a tool that is not there.
    """
    from .agent_runtime.tool_registry import default_registry  # noqa: PLC0415 — lazy: the registry seam is imported at call time so the loop file stays importable without the tools package

    return default_registry.schemas(names)


async def _execute_tool(name: str, args: dict) -> dict:
    """Execute one tool via ToolExecutor (hook layer included).

    Phase 3 P3-21: thin delegate to the tool-registry seam
    (``agent_runtime.tool_registry.default_registry``). The
    executor's before-hooks (config protection, destructive-bash
    deny) run on every call, and same-file mutations are serialized.
    Returns the handler's dict unchanged when available, so the loop's
    tool messages keep their previous shape; failures become
    ``{"error": ...}`` dicts, as before.
    """
    from .agent_runtime.tool_registry import default_registry  # noqa: PLC0415 — lazy: same reason as _tools_schema

    return await default_registry.execute(name, args)



class ToolArgumentsError(ValueError):
    """Tool arguments could not be parsed, or were not an object.

    Raised instead of degrading to ``{}``: executing a call with
    invented empty arguments (pi's truncated-output footgun) is never
    acceptable.
    """


def parse_tool_arguments(raw: Any) -> dict:
    """Parse a tool call's arguments strictly, tolerating weak shapes.

    Returns the parsed object, which must be a dict. Complete-but-
    wrapped arguments from weaker/local providers are unwrapped
    (P17-AUTO-AGENT): an already-parsed dict, a markdown-fenced JSON
    object, and a double-encoded JSON object string. Raises
    :class:`ToolArgumentsError` on unparseable/truncated JSON,
    non-object JSON, or other types — the caller must fail the call
    and tell the model to re-issue it; never execute degraded ``{}``.
    """
    # P18-AUTO-AGENT: size/depth bounds before anything else — huge
    # arguments never reach a handler, approval row or journal, and
    # deep nesting is a teachable refusal, not a RecursionError
    # crash out of the loop.
    from .tools.schemas import (
        MAX_TOOL_ARGUMENT_BYTES,
        tool_argument_bounds_error,
    )

    if isinstance(raw, dict):
        bounds_error = tool_argument_bounds_error(raw)
        if bounds_error is not None:
            raise ToolArgumentsError(bounds_error)
        return dict(raw)
    if not isinstance(raw, str):
        raise ToolArgumentsError(
            f"Tool arguments are not a string (got {type(raw).__name__}). "
            "Re-issue the call with complete JSON arguments.")
    if len(raw.encode("utf-8", "ignore")) > MAX_TOOL_ARGUMENT_BYTES:
        raise ToolArgumentsError(
            f"Tool arguments are too large (over "
            f"{MAX_TOOL_ARGUMENT_BYTES} bytes). Split the work into "
            "smaller calls.")
    text = raw.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if len(lines) >= 2 and lines[-1].strip() == "```":
            text = "\n".join(lines[1:-1]).strip()
    try:
        parsed = json.loads(text or "{}")
        if isinstance(parsed, str):
            # Double-encoded: the arguments JSON was itself quoted.
            parsed = json.loads(parsed)
    except (json.JSONDecodeError, ValueError, RecursionError) as exc:
        raise ToolArgumentsError(
            f"Tool arguments could not be parsed ({exc}); the output may "
            "have been truncated. Do NOT execute with partial arguments — "
            "re-issue the call with complete arguments.") from exc
    if not isinstance(parsed, dict):
        raise ToolArgumentsError(
            "Tool arguments must be a JSON object. Re-issue the call with "
            "complete object arguments.")
    bounds_error = tool_argument_bounds_error(parsed)
    if bounds_error is not None:
        raise ToolArgumentsError(bounds_error)
    return parsed


def _normalise_tool_calls(tool_calls: list) -> list[dict]:
    """Normalise weak-provider tool calls to one shape (P17-AUTO-AGENT).

    Accepts the OpenAI shape (``function.name``/``arguments``), the
    legacy ``function_call`` key, and flat ``name``/``arguments`` at
    the top level; ids/names are coerced to strings (an unhashable
    id used to crash the loop, a non-string name burned every
    iteration on refusals). Arguments pass through untouched —
    :func:`parse_tool_arguments` validates them strictly.
    """
    normalised = []
    for tc in tool_calls:
        fn = _field(tc, "function", None) or _field(tc, "function_call", None)
        name = _field(fn, "name", None) if fn is not None else None
        if not isinstance(name, str) or not name:
            name = _field(tc, "name", "")
        arguments = _field(fn, "arguments", None) if fn is not None else None
        if arguments is None:
            arguments = _field(tc, "arguments", None)
        if arguments is None:
            arguments = _field(tc, "args", None)
        call_id = _field(tc, "id", "")
        if not isinstance(call_id, str):
            call_id = str(call_id) if isinstance(
                call_id, (int, float)) else ""
        if not call_id:
            # RAB-A: an empty id makes the assistant tool_call and
            # its tool result unmatchable for strict providers.
            call_id = f"call-{uuid.uuid4().hex[:12]}"
        normalised.append({
            "id": call_id,
            "type": "function",
            "function": {
                "name": name if isinstance(name, str) else "",
                "arguments": "{}" if arguments is None else arguments,
            },
        })
    return normalised


def _field(obj: Any, name: str, default: Any = None) -> Any:
    """Read a field from a dict-like or attribute-style LLM object."""
    if isinstance(obj, dict):
        return obj.get(name, default)
    getter = getattr(obj, "get", None)
    if callable(getter):
        try:
            return getter(name, default)
        except Exception:  # noqa: BLE001
            pass
    return getattr(obj, name, default)


def extract_usage(resp: Any) -> dict[str, int] | None:
    """Extract real provider usage from a LiteLLM response, or None.

    Accepts attribute-style (``resp.usage.prompt_tokens``) and
    dict-style usage. Returns None when the provider returned no usable
    usage — the caller records that as unknown, never estimates it.
    """
    usage = getattr(resp, "usage", None)
    if usage is None and isinstance(resp, dict):
        usage = resp.get("usage")
    if usage is None:
        return None
    prompt = _field(usage, "prompt_tokens")
    completion = _field(usage, "completion_tokens")
    total = _field(usage, "total_tokens")
    if total is None and prompt is not None and completion is not None:
        total = prompt + completion
    if total is None:
        return None
    # P19-AUTO-AGENT: token counts are non-negative integers. A
    # weaker/buggy provider reporting negative or boolean counts
    # produced negative cost accounting; that usage is unknown,
    # never fabricated into the ledger.
    counts = []
    for value in (prompt, completion, total):
        if value is None:
            counts.append(0)
        elif isinstance(value, bool) or not isinstance(
                value, (int, float)) or value < 0 or (
                isinstance(value, float)
                and not math.isfinite(value)):
            return None
        else:
            counts.append(int(value))
    return {
        "prompt_tokens": counts[0],
        "completion_tokens": counts[1],
        "total_tokens": counts[2],
    }


class CostMeter:
    """Real per-run cost accounting from provider usage objects.

    No flat-rate formula, no ``len(text)//4`` estimate. ``cost_usd``
    is None unless a price per 1K tokens is configured — an unknown
    cost is reported as unknown, not fabricated from a made-up rate.
    """

    def __init__(self, price_per_1k_usd: float | None = None,
                 input_price_per_token: float | None = None,
                 output_price_per_token: float | None = None):
        self.price_per_1k_usd = price_per_1k_usd
        self.input_price_per_token = input_price_per_token
        self.output_price_per_token = output_price_per_token
        self.prompt_tokens = 0
        self.completion_tokens = 0
        self.total_tokens = 0
        self.responses = 0
        self.unknown_responses = 0

    def add(self, usage: dict[str, int] | None) -> bool:
        """Accumulate one response's usage. Returns True when known."""
        self.responses += 1
        if usage is None:
            self.unknown_responses += 1
            logger.warning(
                "provider returned no usage for a response; usage "
                "recorded as unknown (no estimate substituted)")
            return False
        self.prompt_tokens += usage.get("prompt_tokens", 0)
        self.completion_tokens += usage.get("completion_tokens", 0)
        self.total_tokens += usage.get("total_tokens", 0)
        return True

    @property
    def usage_known(self) -> bool:
        return self.unknown_responses == 0 and self.responses > 0

    @property
    def cost_usd(self) -> float | None:
        # Per-token input/output prices (from the provider price table)
        # take precedence: they price prompt and completion tokens
        # separately, which a single flat rate cannot.
        if (self.input_price_per_token is not None
                and self.output_price_per_token is not None):
            return (self.prompt_tokens * self.input_price_per_token
                    + self.completion_tokens * self.output_price_per_token)
        if self.price_per_1k_usd is None:
            return None
        return self.total_tokens * self.price_per_1k_usd / 1000.0

    def budget_exceeded(self, max_cost_usd: float) -> bool | None:
        """True when over budget, False when within, None when the
        cost cannot be determined (unknown usage or no price)."""
        cost = self.cost_usd
        if cost is None:
            return None
        return cost > max_cost_usd

    def snapshot(self) -> dict[str, Any]:
        return {
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "total_tokens": self.total_tokens,
            "responses": self.responses,
            "unknown_responses": self.unknown_responses,
            "usage_known": self.usage_known,
            "cost_usd": self.cost_usd,
            "cost_known": self.cost_usd is not None,
            "input_cost_per_token": self.input_price_per_token,
            "output_cost_per_token": self.output_price_per_token,
        }


async def _llm_with_tools(model_id: str, messages: list[dict],
                          tools: list[dict], db: Any,
                          user_id: str | None = None):
    """Call the model with tools via Sangam's provider stack (DB keys).

    Phase 3 P3-21: thin delegate to the provider-adapter seam
    (``agent_runtime.provider.resolve_adapter``) — the model-id →
    adapter decision and the key resolution live there now. Behaviour
    is unchanged:

    OPT-2 (D-OPT2-1): when the model is the mock provider and the test
    flags are on (``TEST_MODE=1`` + ``SANGAM_MOCK_PROVIDER=1`` — exactly
    the guard the chat path uses), the mock answers the loop directly and
    no key is ever consulted. ``_resolve_model`` still raises for the mock
    when the flags are off, so the mock stays unreachable in production.
    The live-provider path below is untouched.
    """
    from .agent_runtime.provider import resolve_adapter  # noqa: PLC0415 — lazy: the provider seam is imported at call time so the loop file stays importable without the provider stack

    adapter = resolve_adapter(model_id, db, user_id=user_id)
    return await adapter.complete_with_tools(model_id, messages, tools)


# In-memory approval gates: approval_id -> {event, decision, reason, owner_id}.
# This dict is ONLY the live wait mechanism for the /agent/approve
# endpoint. The durable record is the AgentApproval DB row (hooks.py),
# written and transitioned by run_agent; a restart loses the wait, but
# never the decision history.
_approval_gates: dict[str, dict] = {}

# Tools that require approval by default (user can customize via settings)
DEFAULT_APPROVAL_TOOLS = {"write_file", "edit_file", "run_bash", "execute_code"}

# RAD-H: one model response may carry at most this many tool calls
# (the programmatic-tools bound). max_iterations bounds rounds,
# not calls, so a weak model could execute hundreds of distinct
# calls from a single reply — distinct args dodge the loop
# detector and each result then floods the next round's context.
MAX_TOOL_CALLS_PER_RESPONSE = 50


def create_approval_gate(approval_id: str, *, owner_id: str | None = None) -> dict:
    """Create a live approval gate in the authenticated tool scope."""
    import asyncio
    from .auth import tool_owner_id

    gate = {"event": asyncio.Event(), "decision": None, "reason": None,
            "owner_id": owner_id if owner_id is not None else tool_owner_id.get(),
            # P19-PLAN: a chat Agent plan gate carries its recorded
            # steps + task so the decide endpoint validates annotations
            # against what the model actually proposed, never against
            # client-supplied steps. None for ordinary tool approvals.
            "plan_steps": None, "plan_task": None, "plan_result": None}
    _approval_gates[approval_id] = gate
    return gate


def approval_gate_owner(approval_id: str) -> str | None:
    """Owner of the live gate for ``approval_id``, or None.

    Peek only — never consumes the gate. The decide endpoint uses
    it to attribute a durable approval row that carries no run_id:
    such a row is decidable only while its live gate is owned by
    the caller (FIX30-BACKEND)."""
    gate = _approval_gates.get(approval_id)
    return gate["owner_id"] if gate is not None else None


def resolve_approval(approval_id: str, approved: bool,
                     reason: str | None = None, *, owner_id: str | None = None,
                     edited_instruction: str | None = None) -> bool:
    """Resolve a pending approval from its owning account or local caller.

    ``edited_instruction`` (P3-11) is reviewer direction supplied
    with an approval — the waiting stage gate reads it off the gate
    dict and passes it into the stage as direction. It is only
    honoured on approval; a denial wins over any edit.
    """
    # P21-AUTO-AGENT: a decision is a real boolean — a truthy
    # "false" from a weak client must never approve a risky call
    # (the deferred tray learned this in P20; the live gate had not).
    if not isinstance(approved, bool):
        return False
    gate = _approval_gates.get(approval_id)
    if gate is None or gate["owner_id"] != owner_id:
        return False
    _approval_gates.pop(approval_id)
    gate["decision"] = approved
    gate["reason"] = reason
    gate["edited_instruction"] = edited_instruction
    gate["event"].set()
    return True


def resolve_plan_decision(approval_id: str, decision: str,
                          annotations: list[dict] | None, *,
                          owner_id: str | None = None) -> dict | None:
    """Decide a waiting chat Agent plan (P19-PLAN).

    Returns the ``apply_annotations`` result, or None when there is no
    such plan gate for this owner (unknown id, another account, an
    ordinary tool approval, or already decided — one uniform answer).
    Invalid annotations raise ValueError and do NOT consume the gate,
    so the user can fix them and decide again. The steps validated
    against are the ones recorded on the gate when the plan was
    proposed, never steps supplied by the client.
    """
    gate = _approval_gates.get(approval_id)
    if gate is None or gate["owner_id"] != owner_id \
            or not gate.get("plan_steps"):
        return None
    result = apply_annotations(
        task=str(gate.get("plan_task") or ""),
        steps=gate["plan_steps"], decision=decision,
        annotations=annotations)
    _approval_gates.pop(approval_id)
    gate["decision"] = result["status"] != "rejected"
    gate["plan_result"] = result
    gate["event"].set()
    return result


async def await_approval_gate(gate: dict, approval_id: str, *,
                              db: Any, timeout: float,
                              timeout_reason: str) -> dict:
    """Wait for one approval gate; return its outcome exactly once.

    ``{"decision": True|False|None, "timed_out": bool, "reason": ...,
    "edited_instruction": ...}`` — ``decision`` is None only on a
    genuine timeout. P22-AUTO-AGENT (P21 leftover): the decide
    endpoint claims the durable row BEFORE waking the gate, so a
    decision claimed in the same moment the wait times out used to
    be reported as a timeout and the approved call was skipped,
    while the record said approved. On timeout this waiter first
    honours a decision already set on the gate, then tries to claim
    the timeout transition — if that fails because a decision won
    the row, the recorded decision (and its edit) is honoured
    instead. The decision transition itself stays with the caller,
    preserving each site's existing record; only the timeout
    transition happens here. Cancellation propagates.
    """
    try:
        await asyncio.wait_for(gate["event"].wait(), timeout=timeout)
    except asyncio.CancelledError:
        # FIX27-SEC: a cancelled run left the durable row pending
        # in the inbox/strip/telling — decidable later for work
        # nobody waited for (the chat tray learned this in
        # FIX26; the main tool gate and stage gate already close
        # their rows, the wait_timer/diary_write/ask_user sites
        # did not). Close it here, shielded and bounded, so
        # every caller inherits it; the exactly-once transition
        # means a decision that already landed still stands.
        if db is not None:
            from anyio import move_on_after

            with move_on_after(1, shield=True):
                await transition_approval_row(
                    db, approval_id, "cancelled",
                    "The run stopped during review.")
        raise
    except TimeoutError:
        if gate.get("decision") is not None:
            return {"decision": bool(gate["decision"]),
                    "timed_out": False,
                    "reason": gate.get("reason"),
                    "edited_instruction": gate.get("edited_instruction")}
        if db is not None:
            claimed = await transition_approval_row(
                db, approval_id, "timeout", timeout_reason)
            if not claimed:
                from .hooks import AgentApproval

                row = await db.get(AgentApproval, approval_id)
                if row is not None:
                    await db.refresh(row)
                if row is not None and row.status in (
                        "approved", "denied"):
                    reason = row.reason or ""
                    edited = None
                    if reason.startswith(EDITED_PREFIX):
                        edited = reason[len(EDITED_PREFIX):] or None
                    return {"decision": row.status == "approved",
                            "timed_out": False,
                            "reason": reason or None,
                            "edited_instruction": edited}
        return {"decision": None, "timed_out": True,
                "reason": None, "edited_instruction": None}
    finally:
        _approval_gates.pop(approval_id, None)
    return {"decision": bool(gate.get("decision")),
            "timed_out": False,
            "reason": gate.get("reason"),
            "edited_instruction": gate.get("edited_instruction")}


async def run_agent(task: str, model_id: str, db: Any,
                    user_id: str | None = None,
                    tool_names: list[str] | None = None,
                    system_prompt: str = CHAT_AGENT_SYSTEM,
                    max_iterations: int = 8,
                    extra_system: str = "",
                    require_approval: list[str] | None = None,
                    approval_timeout: float = 120.0,
                    max_cost_usd: float = 0.0,
                    on_usage: Any = None,
                    max_tools_per_run: int = 0,
                    approval_policy: str = "default",
                    price_per_1k_usd: float | None = None,
                    on_usage_detail: Any = None,
                    stop_check_budget_s: float = 120.0,
                    run_id: str | None = None,
                    max_tokens: int = 0,
                    error_storm_limit: int = 5,
                    # Phase 3 P3-15: project-scoped learnings ride in the
                    # system prompt and scope the decision check.
                    project_id: str | None = None,
                    # Phase 3 P3-21 (pi layering): optional seam
                    # injection for tests — a restricted
                    # ``AgentToolRegistry`` (the turn contract is built
                    # from it, so a tool dropped from the registry is
                    # refused even when the allowed list names it) or
                    # a ``ProviderAdapter`` (used instead of the
                    # ``_llm_with_tools`` delegate). Both default to
                    # the module-level seams; no existing caller
                    # passes them, so no call shape changes.
                    tool_registry: Any = None,
                    provider_adapter: Any = None,
                    # Phase 3 P3-34: per-turn tool selection (D-P334-2).
                    # ``max_tools_per_turn`` is the cap N on tools
                    # offered to the model on one turn (default 5 —
                    # see ``agent_runtime.tool_selection``); 0 means
                    # "no selection, offer the whole allowed list".
                    # ``tool_selector`` is an injectable
                    # ``select_tools``-shaped callable for tests.
                    max_tools_per_turn: int = 5,
                    tool_selector: Any = None,
                    # RY-F: opt-in connected-tool (MCP/OpenAPI) offering.
                    include_dynamic_tools: bool = False,
                    # Phase 3 P3-37: opt-in pre-flight scan (off by
                    # default). When True, the prompt + tool list +
                    # planned writes are scanned BEFORE the first
                    # model call; a blocking finding yields a single
                    # error step and the model is never called.
                    preflight: bool = False,
                    planned_writes: list[str] | None = None,
                    # Phase 3 P3-59: durable conversation checkpoint
                    # (pi-durable). ``initial_messages`` resumes a run
                    # from a checkpointed conversation (the checkpoint
                    # carries system + history verbatim; the fresh
                    # enrichment below is skipped for it). ``persist_
                    # conversation`` saves the message history after
                    # every turn under ``run_id`` (off by default, so
                    # existing resume semantics do not change silently;
                    # a save failure never breaks the run).
                    initial_messages: list[dict] | None = None,
                    persist_conversation: bool = False,
                    # Phase 3 P3-68: injectable typed-decision engine
                    # for the destructive-command ask tier (tests pass
                    # a stub; production builds the provider engine
                    # from model_id). None = provider engine.
                    decision_engine: Any = None,
                    # P7-13: deferred tool search + mid-run steering.
                    # ``deferred_tools`` offers only the search_tools
                    # meta tool first; matched tools load for later
                    # iterations and unloaded tools are refused by
                    # the turn contract. ``steering_source`` is an
                    # async callable returning pending user steering
                    # messages, drained at each iteration boundary
                    # and injected as user messages.
                    deferred_tools: bool = False,
                    steering_source: Any = None,
                    # P8-CODE-2: accept-edits/auto classifier modes.
                    permission_mode: str = "ask",
                    # P8-AGENT-2: async (title, body) -> dict diary
                    # writer for the running saved agent, or None.
                    # diary_write without it is an honest error.
                    diary_writer: Any = None,
                    # P19-PLAN: chat Agent "Plan first" (opt-in, off
                    # by default so every other surface is unchanged).
                    # The model first proposes numbered steps with no
                    # tools offered; the run waits on the plan gate
                    # for the user's edit/note/skip/reject/approve,
                    # then executes the approved direction with the
                    # usual per-tool approvals untouched.
                    plan_first: bool = False,
                    plan_approval_timeout: float = 600.0):
    """Generalized agent loop. Yields AgentStep events for SSE streaming.

    Batch 5: at the START of the loop, skills are matched deterministically
    (match_skills) and fired skills' content is injected into the system
    prompt. Matching failures degrade silently (log line, run continues).
    max_tools_per_run (0 = unlimited) budgets fired skills + tool calls:
    firing stops once the budget is reached.

    Wave 1: ``approval_policy`` ("default" | "automatic" | "always_ask")
    is evaluated through the risk-tier policy on every call; a
    blacklisted call is denied even under "automatic". ``on_usage``
    receives the real total token count, or None when the provider
    returned no usage; ``on_usage_detail`` (when given) receives the
    full CostMeter snapshot. ``price_per_1k_usd`` enables USD budget
    enforcement; without it (or without usage) a budget is logged as
    unenforceable, never enforced on a fabricated number.

    P3-3 (run guardrails): ``run_id`` ties the loop to its durable
    run record — approval rows carry it, and tool calls are journaled
    under it for exactly-once execution (a completed call is never
    re-run; a call cut short by a crash is reported as interrupted
    with an unknown result, never silently re-executed). ``max_tokens``
    (0 = no cap) is the per-run token ceiling; ``error_storm_limit``
    is the consecutive-error count that trips the circuit breaker.
    The breaker (token cap + spend ceiling + error storm + loop trip)
    stops the run with a plain-language error step, never auto-retries.
    Shell commands are classified before the policy evaluation:
    a ``block`` verdict is never executed under any policy, and an
    ``ask`` verdict forces the approval gate even under "automatic".

    P3-21 (pi layering): the three layers are separate seams behind
    this API — the provider adapter (``agent_runtime.provider``,
    reached via ``_llm_with_tools``), the loop core
    (``agent_runtime.loop_core.LoopCore``: the frozen per-turn
    ``TurnContract`` + tool-call planning), and the tool registry
    (``agent_runtime.tool_registry``, reached via ``_tools_schema``
    / ``_execute_tool``). The loop drives the seams; it implements
    none of them. Behaviour is unchanged: the model is offered the
    allowed tools, and a call the contract refuses yields the same
    "unavailable" tool result as before.

    P3-59 (pi-durable, D-P59-1/D-P59-2): the offered schemas now
    come from the same registry the contract is built from (before,
    a restricted registry still offered the dropped tool's schema —
    the contract refused it, but the model saw it). ``initial_
    messages`` resumes a run from a durable conversation checkpoint
    (``durable_conversations``); ``persist_conversation`` saves the
    message history after every turn under ``run_id`` (off by
    default, so existing resume semantics do not change silently).

    P3-34 (per-turn tool selection): before each turn the loop
    narrows the allowed list to the relevant subset
    (``LoopCore.select_for_turn`` — embedding match against tool
    descriptions, capped at ``max_tools_per_turn``) and re-freezes
    the contract on the narrowed set, so the model is only ever
    sent the selected schemas. When the selection narrows the set,
    the chosen subset + scores are yielded as a thought step, so
    the selection is explainable on the run. Selection is
    fail-open: an embedding failure offers the whole allowed list
    instead of removing tools.
    """
    from .agent_runtime.loop_core import LoopCore  # noqa: PLC0415 — lazy: the loop core is imported at call time so the loop file stays importable without the agent_runtime package
    from .agent_runtime.tool_registry import (  # noqa: PLC0415 — lazy: same reason as LoopCore
        default_registry as _default_tool_registry,
    )
    from .hooks import (format_stop_report,
                        record_approval_row, run_stop_checks,
                        transition_approval_row)
    from .instincts import get_relevant_instincts
    from .permission_policy import DEFAULT_POLICY
    from .run_guardrails import (
        CircuitBreaker, classify_shell_command,
        journal_claim, journal_complete, journal_key,
    )

    allowed_tools = CHAT_AGENT_TOOLS if tool_names is None else tool_names
    # RAA-F+G judge F1: computer control is owner-session only.
    # Any other context (automation/delegated/durable/night —
    # cleared to None — paired phone, PAT) does not even get the
    # tools offered; the handler refusal is the second lock.
    from .auth import tool_auth_kind as _tool_auth_kind

    if _tool_auth_kind.get() != "session":
        allowed_tools = [t for t in allowed_tools
                         if not str(t).startswith("computer_")]
    # P3-59 (pi layering, D-P59-1): the offered schemas come from the
    # SAME registry the contract is built from — before this fix
    # they came from the default registry even when a restricted
    # registry was injected, so the model was offered tools the
    # contract refuses. With the default registry this is the same
    # object, so behaviour is unchanged for every existing caller.
    core = LoopCore(
        registry=tool_registry if tool_registry is not None
        else _default_tool_registry)
    if include_dynamic_tools:
        # RY-F: enabled connected tools (MCP mcp_* / imported api_*)
        # join the run; the permission policy still asks per
        # non-read-only dynamic call, and plan/read-only callers
        # simply do not opt in.
        allowed_tools = list(allowed_tools) + [
            name for name in core.registry.names()
            if name.startswith(("mcp_", "api_"))
            and name not in allowed_tools
            and core.registry.is_enabled(name)]
    tools = core.registry.schemas(allowed_tools)
    # P3-21 (pi layering): the loop core freezes the turn contract
    # from the allowed list and the registry (offered = allowed ∩
    # registered). The schemas above are what the model is OFFERED
    # and the contract below is what is EXECUTABLE — now from the
    # same registry, so offered ⊆ executable by construction; a call
    # the contract refuses is never executed and never substituted.
    core.begin_turn(allowed_tools)
    system = system_prompt
    instincts = get_relevant_instincts(task)
    if instincts:
        system += "\nLearned instincts (apply when relevant):\n" + "\n".join(
            f"- {i}" for i in instincts)
    # Phase 3 P3-15: learnings from earlier sessions ride in the system
    # prompt (D-P315-7). Empty when nothing applies, so the prompt is
    # byte-identical for runs with no learnings. Best-effort: a failure
    # here never breaks the run.
    try:
        from .learnings import learnings_context  # noqa: PLC0415 — lazy: learnings import at call time keeps the loop importable without the store
        # FIX29-B: file scan off the event loop.
        _learnings = await asyncio.to_thread(
            learnings_context, user_id=user_id or "",
            project_id=project_id)
        if _learnings:
            system += "\n" + _learnings
    except Exception as exc:  # noqa: BLE001 — injection never breaks a run
        logger.warning("learnings injection failed: %s", exc)
    # Batch 5 auto-invocation (failures never break the run).
    fired_skills: list[Any] = []
    try:
        from .skills.registry import get_registry
        all_skills = list(get_registry().skills.values())
        budget_for_skills = max_tools_per_run if max_tools_per_run > 0 else 5
        fired_skills = match_skills(task, all_skills, max_skills=budget_for_skills)
    except Exception as exc:  # noqa: BLE001 — degrade silently
        logger.warning("skill auto-invocation failed: %s", exc)
        fired_skills = []
    if fired_skills:
        # Deep-read Wave 2 (skills): progressive disclosure under a
        # per-run budget — descriptions for every fired skill, the body
        # of only the top-ranked (invoked) skill, lazy references named
        # but never loaded, and skill scripts NEVER pasted into context
        # (scripts run only via the approval-gated path; their stdout
        # returns as a tool observation). User-only skills
        # (model_invocation=False / invocation=user) never auto-fire.
        # This block is the ONLY code_agent.py section this wave owns.
        try:
            from .skills.registry import (
                is_model_callable,
                progressive_injection,
            )
            fired_skills = [s for s in fired_skills if is_model_callable(s)]
            injection = progressive_injection(fired_skills)
            system += ("\nAuto-invoked skills (follow when relevant):\n"
                       + injection["text"])
        except Exception as exc:  # noqa: BLE001 — injection never breaks a run
            logger.warning("skill injection failed, using descriptions only: %s", exc)
            chunks = []
            for skill in fired_skills:
                desc = _skill_field(skill, "description", "") or ""
                chunks.append(f"## {_skill_field(skill, 'name', 'skill')}\n{desc[:300]}")
            system += ("\nAuto-invoked skills (follow when relevant):\n"
                       + "\n\n".join(chunks))
    if extra_system:
        system += "\n" + extra_system
    if initial_messages:
        # P3-59 resume path: the checkpoint carries system + history
        # verbatim — the fresh enrichment above (instincts, learnings,
        # fired skills, extra_system) is already baked into the
        # recorded system message, so it is not re-applied here.
        messages = [dict(m) for m in initial_messages
                    if isinstance(m, dict)]
        if not messages:
            messages = [
                {"role": "system", "content": system},
                {"role": "user", "content": task},
            ]
    else:
        messages = [
            {"role": "system", "content": system},
            {"role": "user", "content": task},
        ]

    # Phase 3 P3-37: opt-in pre-flight scan, before the first model
    # call. A block yields one error step and the run ends here — the
    # provider is never called. A warn yields a thought step naming
    # the findings and the run continues. Off by default, so existing
    # flows keep their exact behaviour.
    if preflight:
        try:
            from .enforced_loop import format_preflight_findings, preflight_scan  # noqa: PLC0415 — lazy: keeps the loop importable without the enforced-loop module
            _scan = preflight_scan(
                task, tool_names=list(allowed_tools),
                planned_writes=planned_writes)
            if _scan["blocked"]:
                yield AgentStep(kind="error", content=(
                    "Pre-flight scan blocked this run:\n"
                    + format_preflight_findings(_scan)))
                return
            if _scan["findings"]:
                yield AgentStep(kind="thought", content=(
                    "Pre-flight scan warnings:\n"
                    + format_preflight_findings(_scan)))
        except Exception as exc:  # noqa: BLE001 — a scan failure never blocks the run
            logger.warning("pre-flight scan failed, continuing: %s", exc)

    yield AgentStep(kind="thought", content="Agent starting…")
    if fired_skills:
        yield AgentStep(
            kind="thought",
            content="Auto-invoked skills: " + ", ".join(
                str(_skill_field(s, "name", "?")) for s in fired_skills))

    tools_executed = 0
    # P10 milestone fix: tools already used in this run stay offered
    # on later turns (stickiness). Per-turn relevance re-ranking can
    # otherwise drop the very tool the model is mid-workflow with
    # (new note tools crowded out read_file after one read), which
    # also starved the loop-trip guardrail of the repeated calls it
    # exists to catch.
    _used_tools: list[str] = []
    # Price the run from the provider price table when no explicit
    # flat rate was given. Before this, no production caller passed a
    # price, so every saved agent cost_budget was unenforceable and
    # every run reported cost_known False. A failed lookup leaves the
    # meter unpriced (unknown, never fabricated), exactly as before.
    _input_price = _output_price = None
    if price_per_1k_usd is None:
        try:
            from .providers import _resolve_model
            from .providers.pricing import model_prices
            _prices = model_prices(_resolve_model(model_id)[1])
            if _prices is not None:
                _input_price, _output_price = _prices
        except Exception:  # noqa: BLE001 — pricing is best-effort
            _input_price = _output_price = None
    meter = CostMeter(price_per_1k_usd=price_per_1k_usd,
                      input_price_per_token=_input_price,
                      output_price_per_token=_output_price)
    # P3-3 circuit breaker: token cap + spend ceiling + error storm +
    # loop trip (LoopDetector lives inside the breaker now — the trip
    # message is unchanged, so existing loop tests still match).
    breaker = CircuitBreaker(max_tokens=max_tokens,
                             max_cost_usd=max_cost_usd,
                             error_storm_limit=error_storm_limit)
    touched_files: list[str] = []
    last_text = ""
    budget_warned = False

    async def _decision_hold_step(summary: str) -> AgentStep | None:
        """Phase 3 P3-15 decision guard (D-P315-6): when the run touched
        files, check the change against recorded learnings. A conflict
        returns the step that holds finalisation; None passes silently.
        Best-effort — a failure here never breaks the run."""
        if not touched_files:
            return None
        try:
            from .learnings import check_change, format_conflicts  # noqa: PLC0415 — lazy: learnings import at call time keeps the loop importable without the store
            # FIX29-B: file scan off the event loop.
            verdict = await asyncio.to_thread(
                check_change, list(touched_files), summary,
                user_id=user_id or "", project_id=project_id,
                run_id=run_id)
        except Exception as exc:  # noqa: BLE001 — guard never breaks a run
            logger.warning("decision check failed: %s", exc)
            return None
        if not verdict["blocked"]:
            return None
        return AgentStep(kind="decision_conflict",
                         content=format_conflicts(verdict["conflicts"]))

    def _stop_report_step() -> AgentStep | None:
        if not touched_files:
            return None
        try:
            report = format_stop_report(
                run_stop_checks(touched_files, budget_s=stop_check_budget_s))
        except Exception as exc:  # noqa: BLE001 — Stop hook never breaks a run
            logger.warning("Stop hook failed: %s", exc)
            return None
        if not report:
            return None
        return AgentStep(kind="thought", content=report)

    async def _checkpoint_conversation() -> None:
        """Phase 3 P3-59: persist the loop's message history for this
        run when ``persist_conversation`` is on (needs a run id + a
        user + a db session). Best-effort — a checkpoint failure
        never breaks the run; the loop keeps its in-memory history
        and the next turn tries again."""
        if not persist_conversation or not run_id or not user_id \
                or db is None:
            return
        try:
            from .durable_conversations import (  # noqa: PLC0415 — lazy: keeps the loop importable without the durable store
                save_conversation_checkpoint,
            )

            await save_conversation_checkpoint(
                db, run_id=run_id, user_id=user_id, messages=messages)
        except Exception:  # noqa: BLE001 — checkpointing never breaks the run
            logger.warning("conversation checkpoint failed for run %s",
                           run_id, exc_info=True)

    # P19-PLAN: chat Agent "Plan first". One planning call with NO
    # tools offered — nothing can run, read or write, before the user
    # approves — then the run waits on the plan gate. An unparseable
    # plan, a model that tries to act instead of planning, a cut-off
    # reply, a rejection, or a review timeout all end the run with
    # nothing done; the run never silently proceeds unplanned. On
    # approval the annotated plan becomes authoritative direction for
    # the loop below, and per-tool approval applies exactly as usual
    # (plan approval pre-approves no tool call).
    if plan_first:
        # `asyncio`/`uuid` are locals elsewhere in this loop (function-
        # level imports in the intercepted-tools branch), so alias here.
        import asyncio as _plan_asyncio  # noqa: PLC0415
        import uuid as _plan_uuid  # noqa: PLC0415
        yield AgentStep(kind="thought", content=(
            "Plan first: asking the model for a plan. Nothing will be "
            "changed until you approve it."))
        _plan_tools_note = (
            "\n\nTools you will have after approval: "
            + ", ".join(allowed_tools) + "."
            if allowed_tools else
            "\n\nYou will have no tools after approval; the steps are "
            "what you will write in your answer.")
        try:
            if provider_adapter is not None:
                _plan_resp = await provider_adapter.complete_with_tools(
                    model_id,
                    [{"role": "system",
                      "content": CHAT_PLAN_FIRST_SYSTEM + _plan_tools_note},
                     {"role": "user", "content": task}],
                    [])
            else:
                _plan_resp = await _llm_with_tools(
                    model_id,
                    [{"role": "system",
                      "content": CHAT_PLAN_FIRST_SYSTEM + _plan_tools_note},
                     {"role": "user", "content": task}],
                    [], db, user_id=user_id)
        except Exception as exc:  # noqa: BLE001 — honest plan failure
            logger.warning("plan-first failed", exc_info=True)
            yield AgentStep(kind="error", content=(
                "Plan first could not get a plan, so nothing "
                "was done. " + plain_run_error(exc)))
            return
        meter.add(extract_usage(_plan_resp))
        if on_usage_detail:
            try:
                on_usage_detail(meter.snapshot())
            except Exception:  # noqa: BLE001, SIM105 — usage never breaks a run
                pass
        _plan_choices = _field(_plan_resp, "choices") or []
        _plan_msg = (_field(_plan_choices[0], "message", {}) or {}
                     if isinstance(_plan_choices, list) and _plan_choices
                     else {})
        _plan_calls = _field(_plan_msg, "tool_calls") or []
        _plan_text = _field(_plan_msg, "content") or ""
        if isinstance(_plan_text, list):
            _plan_text = "".join(
                str(_field(part, "text") or "")
                if not isinstance(part, str) else part
                for part in _plan_text)
        elif not isinstance(_plan_text, str):
            _plan_text = str(_plan_text)
        _plan_finish = (_field(_plan_choices[0], "finish_reason")
                        if isinstance(_plan_choices, list)
                        and _plan_choices else None)
        if _plan_calls:
            yield AgentStep(kind="error", content=(
                "Plan first: the model tried to use a tool before "
                "showing a plan, so the run stopped and nothing was "
                "done. Try again, or turn Plan first off."))
            return
        if _plan_finish in ("length", "content_filter"):
            yield AgentStep(kind="error", content=(
                "Plan first: the model's plan was cut off ("
                + ("it ran out of room" if _plan_finish == "length"
                   else "the safety check stopped it")
                + "), so it is incomplete and nothing was done. "
                "Try again or pick another model."))
            return
        _plan_steps = parse_plan_steps(_plan_text)
        if not _plan_steps:
            yield AgentStep(kind="error", content=(
                "Plan first: the model did not give a numbered plan "
                "that could be reviewed, so nothing was done. Try "
                "again, pick another model, or turn Plan first off."))
            return
        _plan_gate_id = f"plan-{_plan_uuid.uuid4().hex[:12]}"
        _plan_gate = create_approval_gate(_plan_gate_id, owner_id=user_id)
        _plan_gate["plan_steps"] = _plan_steps
        _plan_gate["plan_task"] = task
        yield AgentStep(
            kind="plan",
            content=(f"Plan ready — {len(_plan_steps)} step(s) to "
                     "review. Edit, add a note, or skip any step, "
                     "then approve to start. Nothing has been done "
                     "yet."),
            tool_args={"steps": _plan_steps, "task": task,
                       "surface": "chat-agent"},
            approval_id=_plan_gate_id)
        _plan_timeout = max(0.05, min(float(plan_approval_timeout or 600),
                                      1800.0))
        try:
            await _plan_asyncio.wait_for(_plan_gate["event"].wait(),
                                   timeout=_plan_timeout)
        except TimeoutError:
            _approval_gates.pop(_plan_gate_id, None)
            yield AgentStep(
                kind="error",
                content=("Plan review timed out, so nothing was done. "
                         "Send the request again when you are ready."),
                approval_id=_plan_gate_id)
            return
        except (_plan_asyncio.CancelledError, GeneratorExit):
            _approval_gates.pop(_plan_gate_id, None)
            raise
        _plan_result = _plan_gate.get("plan_result")
        if _plan_result is None:
            # Decided through the plain approve/deny path (e.g. the
            # approvals inbox): approve = the plan as proposed,
            # deny = rejected. No annotations ride that path.
            _plan_result = apply_annotations(
                task=task, steps=_plan_steps,
                decision="approve" if _plan_gate.get("decision")
                else "reject",
                annotations=[])
        yield AgentStep(
            kind="plan_decision",
            content=("Plan "
                     + _plan_result["status"].replace("_", " ")
                     + " by the user."),
            tool_args={"status": _plan_result["status"],
                       "steps": _plan_result["steps"],
                       "surface": "chat-agent"})
        if _plan_result["status"] == "rejected":
            yield AgentStep(kind="answer", content=(
                "Plan rejected — nothing was done. Tell me what you "
                "would like instead, or send the request again "
                "without Plan first."))
            return
        messages.append({"role": "assistant", "content": _plan_text})
        messages.append({"role": "user", "content": (
            _plan_result["execution_task"]
            + "\n\nTool approvals still apply exactly as usual: "
              "approving this plan did not pre-approve any tool "
              "call, and writes still ask first.")})

    _loaded_tools: list[str] = []
    for _ in range(max_iterations):
        # P7-13 steering: drain pending user steering at the
        # iteration boundary and inject it before the next model
        # call, so it genuinely redirects the run.
        if steering_source is not None:
            try:
                _steer = await steering_source()
            except Exception:  # noqa: BLE001 — steering never breaks a run
                _steer = []
            for _note in _steer or []:
                if str(_note).strip():
                    messages.append({"role": "user", "content": (
                        "[Steering from the user mid-run — adjust your "
                        f"approach accordingly]\n{_note}")})
                    yield AgentStep(kind="thought",
                                    content=f"Steering received: {_note}")
        # P7-13 deferred tool search: only loaded tools are offered
        # (plus the search meta tool); the contract refuses anything
        # not yet loaded, so the model must search before calling.
        if deferred_tools:
            from .chat_depth import SEARCH_TOOLS_SCHEMA  # noqa: PLC0415
            tools = [SEARCH_TOOLS_SCHEMA] + core.registry.schemas(_loaded_tools)
            core.begin_turn(allowed_tools, selected=list(_loaded_tools))
        # P3-34: per-turn tool selection — narrow the offered set
        # by relevance to the task + the latest turn text, then
        # re-freeze the contract on the narrowed set (the contract
        # still enforces offered = selected ∩ allowed ∩ registered).
        # The selection query is the task plus the latest message
        # text, so a turn that has moved on to a new sub-task
        # re-selects for that sub-task. Skipped when the cap is 0
        # (no selection) or the allowed list already fits the cap
        # (``select_for_turn`` returns it whole, without embedding).
        # A narrowed selection is yielded as a thought step — the
        # chosen subset + scores, recorded on the run.
        if max_tools_per_turn > 0 and not deferred_tools:
            _selection_query = task
            if messages:
                _last = messages[-1].get("content") if isinstance(messages[-1], dict) else ""
                if isinstance(_last, str) and _last.strip():
                    _selection_query = f"{task}\n{_last[:500]}"
            try:
                _selection = core.select_for_turn(
                    _selection_query, allowed_tools,
                    max_tools=max_tools_per_turn, selector=tool_selector)
                _selected = _selection.get("selected") or list(allowed_tools)
            except Exception as exc:  # noqa: BLE001 — selection never breaks a run
                logger.warning("tool selection failed, offering all tools: %s", exc)
                _selected = list(allowed_tools)
                _selection = {"selected": _selected, "scores": {},
                              "narrowed": False, "fallback": True,
                              "offered": list(allowed_tools)}
            if _used_tools and _selection.get("narrowed"):
                _scores_all = _selection.get("scores") or {}
                for _used in _used_tools:
                    if _used in allowed_tools and _used not in _selected:
                        _swappable = [n for n in _selected
                                      if n not in _used_tools]
                        if not _swappable:
                            break
                        _drop = min(_swappable,
                                    key=lambda n: _scores_all.get(n, 0.0))
                        _selected[_selected.index(_drop)] = _used
            tools = core.registry.schemas(_selected)
            core.begin_turn(allowed_tools, selected=_selected)
            if _selection.get("narrowed"):
                _scores = _selection.get("scores") or {}
                _score_text = ", ".join(
                    f"{name}={_scores.get(name, 0.0):.2f}"
                    for name in _selected)
                yield AgentStep(
                    kind="thought",
                    content=("Tools selected for this turn "
                             f"({len(_selected)} of {len(allowed_tools)}): "
                             + ", ".join(_selected)
                             + (f" — relevance: {_score_text}"
                                if _score_text else "")))
        # Real budget check: only enforceable when cost is known.
        if max_cost_usd > 0:
            exceeded = meter.budget_exceeded(max_cost_usd)
            if exceeded is True:
                yield AgentStep(kind="error",
                                content=("This run stopped because it reached "
                                 f"your spending limit "
                                 f"(${max_cost_usd:.2f}). Raise the "
                                 "limit or make the task smaller "
                                 "to run again."))
                return
            if exceeded is None and not budget_warned:
                budget_warned = True
                logger.warning(
                    "cost budget $%.2f cannot be enforced: provider usage "
                    "unknown or no price per 1K tokens configured; "
                    "continuing without a USD budget check", max_cost_usd)
        # P3-3 token cap (checked every iteration, from real usage —
        # never an estimate). The spend ceiling is covered by the
        # block above; the breaker also re-checks it when the cost
        # becomes known mid-run.
        trip = breaker.check_budgets(meter.total_tokens, meter.cost_usd)
        if trip is not None:
            yield AgentStep(kind="error", content=trip)
            return
        try:
            if provider_adapter is not None:
                resp = await provider_adapter.complete_with_tools(
                    model_id, messages, tools)
            else:
                resp = await _llm_with_tools(model_id, messages, tools, db, user_id=user_id)
        except Exception as exc:
            logger.warning("model call failed", exc_info=True)
            yield AgentStep(kind="error",
                            content=plain_run_error(exc))
            return

        # P16-AUTO-AGENT: a weak provider can return no choices at
        # all, list-shaped (parts) content, or a non-list tool_calls
        # — that is an honest error / readable text, never a crash
        # that kills the run with no recorded outcome.
        _choices = _field(resp, "choices") or []
        if not isinstance(_choices, list) or not _choices:
            yield AgentStep(
                kind="error",
                content="The model gave no answer, so this run "
                        "stopped instead of guessing. Try again "
                        "or pick another model.")
            return
        choice = _choices[0]
        msg = _field(choice, "message", {}) or {}
        text = _field(msg, "content") or ""
        if isinstance(text, list):
            text = "".join(
                str(_field(part, "text") or "")
                if not isinstance(part, str) else part
                for part in text)
        elif not isinstance(text, str):
            text = str(text)
        tool_calls = _field(msg, "tool_calls") or []
        if not isinstance(tool_calls, list):
            tool_calls = [tool_calls]
        if not tool_calls and text:
            # P9-AGENT-LIVE structured fallback: a model without
            # native tool calling answers with a sangam-tool
            # directive; run it through the same gates as a native
            # call. Unoffered/malformed directives never execute.
            from .tools.structured_fallback import parse_tool_directives

            _offered = {
                entry.get("function", {}).get("name")
                for entry in tools or [] if isinstance(entry, dict)}
            _directives, _cleaned = parse_tool_directives(
                text, {name for name in _offered if name})
            if _directives:
                text = _cleaned
                tool_calls = [{
                    "id": f"fallback-{index}",
                    "type": "function",
                    "function": {
                        "name": directive["name"],
                        "arguments": json.dumps(directive["arguments"]),
                    },
                } for index, directive in enumerate(_directives)]
        if tool_calls:
            tool_calls = _normalise_tool_calls(tool_calls)
        finish_reason = _field(choice, "finish_reason")
        # Real provider usage — never the old len(text)//4 estimate.
        latest_known = meter.add(extract_usage(resp))
        if on_usage:
            try:
                # Cumulative real tokens, or None when the latest
                # response carried no usage (unknown, not zero).
                on_usage(meter.total_tokens if latest_known else None)
            except Exception:
                pass
        if on_usage_detail:
            try:
                on_usage_detail(meter.snapshot())
            except Exception:
                pass

        if not tool_calls and not text.strip():
            # P17-AUTO-AGENT: an empty reply is a weak-provider
            # failure, not the answer "Done." — say so honestly
            # instead of recording a fake success.
            yield AgentStep(
                kind="error",
                content="The model gave an empty answer, so "
                        "this run stopped instead of guessing. "
                        "Try again or pick another model.")
            return
        if text:
            last_text = text
            yield AgentStep(kind="thought", content=text)
        if text or tool_calls:
            # RAB-A: the assistant turn that asked for tools must
            # carry its tool_calls, or the tool results that
            # follow are orphans strict providers reject (and the
            # model never sees its own call). Arguments are a
            # JSON string on the wire even when a weak provider
            # handed them over already parsed.
            assistant_message: dict[str, Any] = {
                "role": "assistant", "content": text}
            if tool_calls:
                assistant_message["tool_calls"] = [{
                    "id": _field(tc, "id", ""),
                    "type": "function",
                    "function": {
                        "name": _field(
                            _field(tc, "function", {}), "name", ""),
                        "arguments": (
                            _field(_field(tc, "function", {}),
                                   "arguments")
                            if isinstance(
                                _field(_field(tc, "function", {}),
                                       "arguments"), str)
                            else json.dumps(
                                _field(_field(tc, "function", {}),
                                       "arguments") or {},
                                default=str)),
                    },
                } for tc in tool_calls]
            messages.append(assistant_message)
            # P3-59: checkpoint after the assistant turn (the model
            # may not call tools on this turn — the answer path
            # returns right after, so checkpoint here).
            await _checkpoint_conversation()

        if not tool_calls and finish_reason in ("length",
                                                "content_filter"):
            # P18-AUTO-AGENT: a truncated or filtered reply is not a
            # complete answer. Accepting it recorded fake success
            # (automation "completed", chat answer cut mid-sentence).
            yield AgentStep(
                kind="error",
                content=("The model's reply was cut off ("
                         + ("it ran out of room" if finish_reason
                            == "length"
                            else "the safety check stopped it")
                         + "), so it is incomplete and was not "
                         "accepted as the answer. Try again or pick "
                         "another model."))
            return
        if not tool_calls:
            # Phase 3 P3-15: the decision check runs at finalisation
            # (D-P315-6) — a conflict holds the run: no final answer,
            # no stop report; the user records an override and re-runs.
            hold = await _decision_hold_step(text)
            if hold is not None:
                yield hold
                yield AgentStep(
                    kind="error",
                    content="These changes are held because "
                            "they go against something Sangam "
                            "learned from you before. Record an "
                            "exception in Learnings, then run "
                            "again.")
                return
            yield AgentStep(kind="answer", content=text)
            # Phase 3 P3-60: the run-completion contract (D-P60-2).
            # Only for runs whose system prompt carries the contract
            # (code agent) — chat turns keep the plain prompt and
            # record no contract step. The parse reads the model's
            # own close-out sections and never invents a field; an
            # answer without them records an incomplete contract.
            if "Behaviour contract" in system:
                from .agent_runtime.behaviour_contract import (  # noqa: PLC0415 — lazy: same import-at-call-time reason as the learnings block above
                    format_contract_step,
                    parse_run_contract,
                )

                _contract = parse_run_contract(
                    text, task, touched_files=touched_files)
                yield AgentStep(
                    kind="behaviour_contract",
                    content=format_contract_step(_contract),
                    tool_args={
                        "assumptions": _contract["assumptions"],
                        "criteria": _contract["criteria"],
                        "changed_lines": _contract["changed_lines"],
                        "touched_files": _contract["touched_files"],
                        "lite": _contract["lite"],
                        "contract_complete": _contract["contract_complete"],
                    })
            step = _stop_report_step()
            if step is not None:
                yield step
            return

        # Truncated output is poison (pi): a `length` finish reason means
        # arguments may be corrupt, so fail every call — never execute.
        # Repeated truncations trip the error-storm breaker.
        if finish_reason == "length":
            storm = breaker.record_error()
            yield AgentStep(
                kind="error",
                content="The model's answer was cut off, so "
                        "the steps in it were not carried out "
                        "because they may be incomplete. Send "
                        "the task again.")
            if storm is not None:
                yield AgentStep(kind="error", content=storm)
                return
            for tc in tool_calls:
                fname = _field(_field(tc, "function", {}), "name", "")
                messages.append({
                    "role": "tool",
                    "tool_call_id": _field(tc, "id", ""),
                    "name": fname,
                    "content": json.dumps({"error": "Tool call not executed: "
                        "model output was truncated; re-issue the call with "
                        "complete arguments."}),
                })
            continue

        # RAD-H: an oversized batch is refused whole (never partly
        # executed — the model cannot tell which half ran), every
        # call id gets a not-run reply, and repeated oversized
        # batches trip the error storm like repeated truncations.
        if len(tool_calls) > MAX_TOOL_CALLS_PER_RESPONSE:
            storm = breaker.record_error()
            yield AgentStep(
                kind="error",
                content=(
                    f"The model asked for {len(tool_calls)} steps "
                    f"at once, over the limit of "
                    f"{MAX_TOOL_CALLS_PER_RESPONSE} steps in one "
                    "reply, so none of them were carried out. "
                    "Asking it to split the work into smaller "
                    "batches."))
            if storm is not None:
                yield AgentStep(kind="error", content=storm)
                return
            for tc in tool_calls:
                fname = _field(_field(tc, "function", {}), "name", "")
                messages.append({
                    "role": "tool",
                    "tool_call_id": _field(tc, "id", ""),
                    "name": fname,
                    "content": json.dumps({"error": (
                        "Tool call not run: too many tool calls in "
                        f"one reply (over "
                        f"{MAX_TOOL_CALLS_PER_RESPONSE}). Re-issue "
                        "at most "
                        f"{MAX_TOOL_CALLS_PER_RESPONSE} calls, "
                        "then continue with the next batch.")}),
                })
            continue

        # P3-21 (pi layering): the loop core orders the calls
        # (``plan_tool_calls`` groups honouring ``reads``); execution
        # stays sequential in group order, so the observable step
        # order is identical to before. Duplicate ids skip planning
        # (the planner would raise) and run in original order.
        _ids = [_field(tc, "id", "") for tc in tool_calls]
        if len(set(_ids)) == len(_ids):
            _by_id = {_field(tc, "id", ""): tc for tc in tool_calls}
            ordered_calls: list = []
            for _group in core.plan_calls(tool_calls):
                for _planned in _group:
                    _raw = _by_id.get(_planned.id)
                    if _raw is not None:
                        ordered_calls.append(_raw)
            _seen = {_field(tc, "id", "") for tc in ordered_calls}
            ordered_calls.extend(
                tc for tc in tool_calls
                if _field(tc, "id", "") not in _seen)
        else:
            ordered_calls = list(tool_calls)
        for tc in ordered_calls:
            # Batch 5 tool-count budget: fired skills + tools executed.
            if max_tools_per_run > 0 and len(fired_skills) + tools_executed >= max_tools_per_run:
                yield AgentStep(kind="error",
                                content=("This run stopped because it reached "
                                 f"the limit of {max_tools_per_run} "
                                 "steps. Make the task smaller, "
                                 "or run it again to continue."))
                return
            fn = _field(tc, "function", {}) or {}
            fname = _field(fn, "name", "")
            # P3-21 (pi layering): the refusal comes from the frozen
            # turn contract, not from an `in` test on the allowed
            # list — a tool the registry does not have is refused
            # even when the allowed list names it. The message is
            # byte-identical to before.
            if deferred_tools and fname == "search_tools":
                from .chat_depth import search_tools as _search_tools  # noqa: PLC0415
                try:
                    _query = str(parse_tool_arguments(
                        _field(fn, "arguments") or "{}").get("query", ""))
                except Exception:  # noqa: BLE001
                    _query = ""
                _defs = [core.registry.definition(n) for n in allowed_tools]
                _matches = _search_tools(
                    _query, [d for d in _defs if d is not None],
                    allowed=set(allowed_tools))
                for _match in _matches:
                    if _match["name"] not in _loaded_tools:
                        _loaded_tools.append(_match["name"])
                yield AgentStep(
                    kind="tool_result",
                    content=("Loaded tools: " + ", ".join(
                        m["name"] for m in _matches)
                        if _matches else "No tools matched that search."),
                    tool_name="search_tools")
                messages.append({
                    "role": "tool", "tool_call_id": _field(tc, "id", ""),
                    "name": fname,
                    "content": json.dumps({"loaded_tools": _matches}),
                })
                continue
            refusal = core.refusal_for(fname)
            if refusal is not None:
                detail = refusal["error"]
                yield AgentStep(kind="tool_result", content=detail, tool_name=fname)
                messages.append({
                    "role": "tool", "tool_call_id": _field(tc, "id", ""),
                    "name": fname, "content": json.dumps({"error": detail}),
                })
                # P17-AUTO-AGENT: repeated identical refused calls
                # are a loop too — trip instead of burning every
                # iteration and ending "done" at max steps.
                trip = breaker.record_tool_call(
                    fname, {"_refused": str(
                        _field(fn, "arguments"))[:200]})
                if trip is not None:
                    yield AgentStep(kind="error", content=trip)
                    return
                continue
            raw_args = _field(fn, "arguments")
            if raw_args is None:
                raw_args = "{}"
            try:
                fargs = parse_tool_arguments(raw_args)
            except ToolArgumentsError as exc:
                # Never execute with degraded {} arguments.
                logger.warning("tool step not carried out: %s",
                               exc)
                yield AgentStep(
                    kind="error",
                    content="One step the model asked for was "
                            "not carried out because it was "
                            "not in a form Sangam could use. "
                            "The run continues without it.")
                messages.append({
                    "role": "tool", "tool_call_id": _field(tc, "id", ""),
                    "name": fname,
                    "content": json.dumps({"error": str(exc)}),
                })
                # P17-AUTO-AGENT: identical malformed calls trip
                # the loop breaker (the count was recorded before
                # but its trip was never checked).
                trip = breaker.record_tool_call(
                    fname, {"_unparseable": str(raw_args)[:200]})
                if trip is not None:
                    yield AgentStep(kind="error", content=trip)
                    return
                continue
            # RAA seam (judge F1): repair FIRST, like the executor's
            # P10 weak-model repair — the RAA-B pre-approval check
            # validated the raw shape, so repairable calls
            # ({"count": "5"}, flag: "false", enum spelling, a
            # single value for a list, an invented extra key, a
            # null optional) that previously executed were refused
            # and counted toward the error storm. From here on
            # fargs IS the repaired shape: loop detection, the
            # intercepted tools, shell/policy evaluation, the
            # approval card + diff preview, the journal and the
            # executor all judge what will actually run. Bounds
            # were already checked in parse_tool_arguments, so
            # repair never sees oversized/deep arguments. A
            # disabled tool is not repaired (executor order); a
            # non-intercepted one is refused plainly below,
            # before any approval.
            _definition = core.registry.definition(fname)
            if _definition is not None \
                    and core.registry.is_enabled(fname):
                from .tools.schemas import repair_tool_arguments

                fargs, _repair_notes = repair_tool_arguments(
                    _definition.parameters, dict(fargs))
            # Loop detection (P3-3 circuit breaker): 5 identical
            # consecutive calls stop the run and ask the user — never
            # auto-retry with a new strategy. P17-AUTO-AGENT: checked
            # BEFORE the intercepted tools too, so repeated identical
            # diary_write/wait_timer/ask_user calls trip instead of
            # writing/pausing/asking forever.
            trip = breaker.record_tool_call(fname, fargs)
            if trip is not None:
                yield AgentStep(kind="error", content=trip)
                return
            # P8-AGENT-2 agent-in-chat tools, intercepted by the loop:
            # ask_user needs a live gate the UI answers, wait_timer is
            # a bounded pause, diary_write needs the running agent's
            # identity (diary_writer). None of them touch the
            # workspace, so they sit before the policy gate; the
            # read-only tier still refuses diary_write.
            if fname in ("ask_user", "wait_timer", "diary_write"):
                import asyncio as _asyncio
                import uuid as _uuid

                def _tool_reply(payload: dict, _tc=tc, _fname=fname) -> None:
                    messages.append({
                        "role": "tool", "tool_call_id": _field(_tc, "id", ""),
                        "name": _fname, "content": json.dumps(payload)})

                # P18-AUTO-AGENT (P17 leftover): the intercepted tools
                # evaluate the same policy as every other tool. A
                # stored deny_always blocks wait_timer/ask_user too
                # (it used to bypass); a stored ask / always-ask
                # gates wait_timer (ask_user's question IS its gate,
                # diary_write gates below as since P17).
                _stored = None
                if db is not None and user_id:
                    try:
                        from .permission_policy import load_tool_choice

                        _stored = await load_tool_choice(db, user_id, fname)
                    except Exception:  # noqa: BLE001 — matrix default
                        _stored = None
                _decision = DEFAULT_POLICY.evaluate(
                    fname, fargs, approval_policy=approval_policy,
                    require_approval=require_approval,
                    stored_choice=_stored)
                if _decision.decision == "deny":
                    yield AgentStep(
                        kind="tool_result",
                        content=json.dumps({"error": _decision.reason}),
                        tool_name=fname)
                    _tool_reply({"error": _decision.reason})
                    continue

                if fname == "wait_timer":
                    from .agent_depth2 import clean_timer_seconds
                    seconds = clean_timer_seconds(fargs.get("seconds"))
                    if seconds is None:
                        yield AgentStep(kind="tool_result",
                                        content='{"error": "seconds must be 1-300"}',
                                        tool_name=fname)
                        _tool_reply({"error": "seconds must be between 1 and 300"})
                        continue
                    if _decision.decision == "ask":
                        # P18-AUTO-AGENT: stored ask / always-ask
                        # gates the pause like any other tool.
                        approval_id = f"appr-{_uuid.uuid4().hex[:12]}"
                        gate = create_approval_gate(
                            approval_id, owner_id=user_id)
                        try:
                            if db is not None:
                                await record_approval_row(
                                    db, approval_id, fname, fargs,
                                    run_id=run_id)
                            yield AgentStep(
                                kind="approval_needed",
                                content=f"Approval needed: "
                                        f"wait_timer({seconds}s)",
                                tool_name=fname, tool_args=fargs,
                                approval_id=approval_id)
                            outcome = await await_approval_gate(
                                gate, approval_id, db=db,
                                timeout=approval_timeout,
                                timeout_reason="Approval timed out "
                                               "(not a refusal)")
                        except (_asyncio.CancelledError, GeneratorExit):
                            _approval_gates.pop(approval_id, None)
                            raise
                        if outcome["timed_out"]:
                            yield AgentStep(
                                kind="error",
                                content="No approval arrived in "
                                        "time for the waiting "
                                        "step, so it was "
                                        "skipped. That is not a "
                                        "refusal.",
                                approval_id=approval_id)
                            _tool_reply({"error": "Approval timed out "
                                         "(not a refusal). Tool skipped."})
                            continue
                        if not outcome["decision"]:
                            reason = outcome.get("reason") \
                                or "denied by user"
                            if db is not None:
                                await transition_approval_row(
                                    db, approval_id, "denied", reason)
                            yield AgentStep(
                                kind="tool_result",
                                content=f"Denied by user: {reason}",
                                tool_name=fname)
                            _tool_reply({"error": "User denied this "
                                         f"action: {reason}"})
                            continue
                        if db is not None:
                            await transition_approval_row(
                                db, approval_id, "approved")
                    yield AgentStep(kind="tool_call",
                                    content=f"wait_timer({seconds}s)",
                                    tool_name=fname, tool_args=fargs)
                    await _asyncio.sleep(seconds)
                    result = {"ok": True, "waited_seconds": seconds,
                              "reason": str(fargs.get("reason") or "")[:200]}
                    yield AgentStep(kind="tool_result",
                                    content=json.dumps(result), tool_name=fname)
                    _tool_reply(result)
                    tools_executed += 1
                    if fname not in _used_tools:
                        _used_tools.append(fname)
                    continue
                if fname == "diary_write":
                    if diary_writer is None:
                        detail = ("diary_write only works inside a saved "
                                  "agent's run.")
                    elif approval_policy == "read_only":
                        detail = "Read-only agents cannot write diary entries."
                    else:
                        detail = ""
                    if detail:
                        yield AgentStep(kind="tool_result",
                                        content=json.dumps({"error": detail}),
                                        tool_name=fname)
                        _tool_reply({"error": detail})
                        continue
                    title = str(fargs.get("title") or "").strip()[:200]
                    if not title:
                        yield AgentStep(kind="tool_result",
                                        content='{"error": "title is required"}',
                                        tool_name=fname)
                        _tool_reply({"error": "title is required"})
                        continue
                    # P17-AUTO-AGENT: diary_write is ask-tier; the
                    # shared intercepted policy evaluation above
                    # (P18) already handled deny — ask gates here.
                    if _decision.decision == "ask":
                        approval_id = f"appr-{_uuid.uuid4().hex[:12]}"
                        gate = create_approval_gate(
                            approval_id, owner_id=user_id)
                        try:
                            if db is not None:
                                await record_approval_row(
                                    db, approval_id, fname, fargs,
                                    run_id=run_id)
                            yield AgentStep(
                                kind="approval_needed",
                                content=f"Approval needed: diary_write({title})",
                                tool_name=fname, tool_args=fargs,
                                approval_id=approval_id)
                            outcome = await await_approval_gate(
                                gate, approval_id, db=db,
                                timeout=approval_timeout,
                                timeout_reason="Approval timed out "
                                               "(not a refusal)")
                        except (_asyncio.CancelledError, GeneratorExit):
                            _approval_gates.pop(approval_id, None)
                            raise
                        if outcome["timed_out"]:
                            yield AgentStep(
                                kind="error",
                                content="No approval arrived in "
                                        "time to save that diary "
                                        "note, so it was skipped. "
                                        "That is not a refusal.",
                                approval_id=approval_id)
                            _tool_reply({"error": "Approval timed out "
                                         "(not a refusal). Tool skipped."})
                            continue
                        if not outcome["decision"]:
                            reason = outcome.get("reason") \
                                or "denied by user"
                            if db is not None:
                                await transition_approval_row(
                                    db, approval_id, "denied", reason)
                            yield AgentStep(
                                kind="tool_result",
                                content=f"Denied by user: {reason}",
                                tool_name=fname)
                            _tool_reply({"error": "User denied this "
                                         f"action: {reason}"})
                            continue
                        if db is not None:
                            await transition_approval_row(
                                db, approval_id, "approved")
                    yield AgentStep(kind="tool_call",
                                    content=f"diary_write({title})",
                                    tool_name=fname, tool_args=fargs)
                    try:
                        result = await diary_writer(
                            title, str(fargs.get("body") or "")[:4000])
                    except Exception as exc:  # noqa: BLE001
                        result = {"error": f"Diary write failed: {exc}"}
                    yield AgentStep(kind="tool_result",
                                    content=json.dumps(result), tool_name=fname)
                    _tool_reply(result)
                    tools_executed += 1
                    if fname not in _used_tools:
                        _used_tools.append(fname)
                    continue
                # ask_user: park on the approval gate; the answer rides
                # back as the decision's edited_instruction (or reason).
                question = str(fargs.get("question") or "").strip()[:1000]
                # P18-AUTO-AGENT: options as a bare string used to
                # become one option per character.
                _raw_options = fargs.get("options")
                options = [o.strip()[:200] for o in _raw_options
                           if isinstance(o, str) and o.strip()][:6] \
                    if isinstance(_raw_options, (list, tuple)) else []
                if not question:
                    yield AgentStep(kind="tool_result",
                                    content='{"error": "question is required"}',
                                    tool_name=fname)
                    _tool_reply({"error": "question is required"})
                    continue
                approval_id = f"ask-{_uuid.uuid4().hex[:12]}"
                gate = create_approval_gate(approval_id, owner_id=user_id)
                try:
                    if db is not None:
                        await record_approval_row(
                            db, approval_id, fname, fargs, run_id=run_id)
                    yield AgentStep(
                        kind="approval_needed", content=question,
                        tool_name=fname,
                        tool_args={"question": question, "options": options},
                        approval_id=approval_id)
                    outcome = await await_approval_gate(
                        gate, approval_id, db=db,
                        timeout=approval_timeout,
                        timeout_reason="Question timed out "
                                       "(not a refusal)")
                except (_asyncio.CancelledError, GeneratorExit):
                    _approval_gates.pop(approval_id, None)
                    raise
                if outcome["timed_out"]:
                    yield AgentStep(
                        kind="error",
                        content="No answer yet — question timed out "
                                "(not a refusal). Continue without it or "
                                "state your assumption.",
                        approval_id=approval_id)
                    _tool_reply({"error": "User did not answer in time; "
                                          "state your assumption and continue."})
                    continue
                if not outcome["decision"]:
                    reason = outcome.get("reason") \
                        or "declined to answer"
                    _tool_reply({"error": f"User declined to answer: {reason}"})
                    yield AgentStep(kind="tool_result",
                                    content=f"User declined to answer: {reason}",
                                    tool_name=fname)
                    continue
                answer = (outcome.get("edited_instruction")
                          or outcome.get("reason") or "").strip()
                result = {"answer": answer or "(no text — user confirmed)"}
                yield AgentStep(kind="tool_result",
                                content=json.dumps(result), tool_name=fname)
                _tool_reply(result)
                tools_executed += 1
                if fname not in _used_tools:
                    _used_tools.append(fname)
                continue
            # Round AA-B: schema-check the arguments BEFORE the
            # policy/approval gate. The executor always rejected an
            # invalid call, but only after the user was asked to
            # approve it — in an unattended run that meant a full
            # approval-timeout stall for a call that could never
            # execute, and the model could not self-correct until
            # then. Refuse at once, in plain words, with the exact
            # problem handed back to the model. RAA seam: fargs is
            # already the REPAIRED shape (repair ran above, executor
            # order), so only a call still invalid after repair is
            # refused here; a disabled tool likewise refuses now
            # instead of stalling on an approval it can never use.
            if _definition is not None:
                from .tools.schemas import validate_tool_arguments

                if not core.registry.is_enabled(fname):
                    _valid, _validation_error = False, (
                        f"Tool '{fname}' is disabled")
                else:
                    _valid, _validation_error = validate_tool_arguments(
                        _definition, fargs)
                if not _valid:
                    detail = {"error": "Validation error: "
                              f"{_validation_error}"}
                    yield AgentStep(
                        kind="tool_result",
                        content=("One step was not carried out because "
                                 "the model gave it the wrong details "
                                 f"({_validation_error}). Sangam told "
                                 "the model, so it can try again "
                                 "correctly."),
                        tool_name=fname)
                    messages.append({
                        "role": "tool",
                        "tool_call_id": _field(tc, "id", ""),
                        "name": fname,
                        "content": json.dumps(detail),
                    })
                    storm = breaker.record_error()
                    if storm is not None:
                        yield AgentStep(kind="error", content=storm)
                        return
                    continue
            # P3-3 shell guard: classify the command BEFORE the policy
            # evaluation. A `block` verdict is never executed and never
            # gated, under ANY policy. The policy-deny branch below
            # still wins its own wording when the blacklist ALSO
            # denies (the existing "Denied by policy
            # (destructive-bash)" contract); the guard step fires
            # only for destructive commands the policy would have
            # allowed (shutdown, curl|sh, ...). An `ask` verdict
            # forces the approval gate even under the "automatic"
            # policy, closing the hole where a risky-but-not-
            # blacklisted shell command ran silently under
            # "automatic".
            shell_verdict = None
            if fname == "run_bash":
                shell_verdict = classify_shell_command(
                    str(fargs.get("command") or ""))
            # Risk-tier policy in front of the approval gate. A blacklist
            # denial wins even under the automatic policy, with the rule
            # cited; the call is never executed and never gated. The
            # account's stored per-tool choice (D-WF-9, SG-0639) is
            # loaded when a db session + user are available; a missing
            # session degrades to the matrix default, never to a grant.
            stored_choice = None
            if db is not None and user_id:
                try:
                    from .permission_policy import load_tool_choice

                    stored_choice = await load_tool_choice(db, user_id, fname)
                except Exception:  # noqa: BLE001 — degrade to matrix default
                    stored_choice = None
            decision = DEFAULT_POLICY.evaluate(
                fname, fargs, approval_policy=approval_policy,
                require_approval=require_approval, stored_choice=stored_choice)
            if decision.decision == "deny":
                detail = {"error": decision.reason}
                if decision.rule_id:
                    detail["rule"] = decision.rule_id
                if decision.recovery_hint:
                    detail["recovery_hint"] = decision.recovery_hint
                yield AgentStep(kind="tool_result",
                                content=f"Denied by policy"
                                        f" ({decision.rule_id}): {decision.reason}"
                                        + (f" {decision.recovery_hint}"
                                           if decision.recovery_hint else ""),
                                tool_name=fname)
                messages.append({
                    "role": "tool", "tool_call_id": _field(tc, "id", ""),
                    "name": fname,
                    "content": json.dumps(detail),
                })
                continue
            # P3-3 shell-guard block: only reached when the policy
            # did NOT deny — a destructive command the blacklist
            # misses is still never executed and never gated.
            if shell_verdict is not None and shell_verdict.tier == "block":
                detail = {"error": shell_verdict.reason}
                if shell_verdict.rule_id:
                    detail["rule"] = shell_verdict.rule_id
                if shell_verdict.recovery_hint:
                    detail["recovery_hint"] = shell_verdict.recovery_hint
                yield AgentStep(
                    kind="tool_result",
                    content=f"Blocked by shell guard"
                            f" ({shell_verdict.rule_id}): "
                            f"{shell_verdict.reason}"
                            + (f" {shell_verdict.recovery_hint}"
                               if shell_verdict.recovery_hint else ""),
                    tool_name=fname)
                messages.append({
                    "role": "tool", "tool_call_id": _field(tc, "id", ""),
                    "name": fname,
                    "content": json.dumps(detail),
                })
                continue
            needs_approval = decision.decision == "ask" or (
                shell_verdict is not None and shell_verdict.tier == "ask")
            # P8-CODE-2 accept-edits/auto: conservative classifier may
            # downgrade an ask to allow — never over a stored ask, a
            # shell-guard ask/block, or a policy deny (handled above).
            # Every auto-approval is recorded, never silent.
            if (needs_approval
                    and permission_mode in ("accept-edits", "auto")
                    and stored_choice != "ask"
                    and not (shell_verdict is not None
                             and shell_verdict.tier in ("ask", "block"))):
                from .code_depth import classify_approval
                from .tools.builtin import _get_workspace_root
                _cls = classify_approval(
                    permission_mode, fname, fargs,
                    workspace_root=str(_get_workspace_root()))
                if _cls["decision"] == "allow":
                    needs_approval = False
                    yield AgentStep(
                        kind="thought",
                        content=f"Auto-approved ({_cls['reason']}): {fname}",
                        tool_name=fname)
            # P3-68: the destructive-command ask tier consults a typed
            # decision ("is this command safe to auto-apply?") through
            # the GateNode seam before the approval gate — but ONLY
            # when the policy itself did not already ask or deny (a
            # user's explicit requireApproval is never overridden by
            # a model confidence). A confident "yes, safe" passes the
            # gate and the loop acts; anything else — confident "no",
            # below-threshold confidence, abstention, engine failure
            # — blocks the gate and the loop asks, with the
            # probabilities shown in the approval. The consult never
            # breaks the run: a failure abstains, which routes to the
            # human (fail closed).
            decision_record = None
            if (shell_verdict is not None and shell_verdict.tier == "ask"
                    and decision.decision not in ("ask", "deny")):
                decision_gate = None
                try:
                    (decision_record, decision_gate) = \
                        await consult_destructive_command_decision(
                            db=db, user_id=user_id, model_id=model_id,
                            command=str(fargs.get("command") or ""),
                            rule_id=shell_verdict.rule_id,
                            reason=shell_verdict.reason,
                            engine=decision_engine, run_id=run_id)
                except Exception as exc:  # noqa: BLE001 — consult never breaks the run
                    logger.warning("typed-decision consult failed: %s", exc)
                    decision_record, decision_gate = None, None
                if decision_record is not None:
                    # Recorded on the run record (the "decision" kind
                    # is in _RECORDED_STEP_KINDS) — every routing is
                    # recorded, never silent.
                    yield AgentStep(kind="decision",
                                    content=decision_summary_text(decision_record),
                                    tool_name=fname,
                                    tool_args={"decision": decision_record})
                    if decision_gate is not None and decision_gate.open:
                        needs_approval = False
            if needs_approval:
                # FIX29-B: no local `import asyncio` — it shadowed the
                # module import for the whole run_agent scope, so the
                # learnings thread hops above raised UnboundLocalError
                # (swallowed as "injection failed").
                import uuid
                from anyio import move_on_after

                approval_id = f"appr-{uuid.uuid4().hex[:12]}"
                # P18-AUTO-AGENT: the gate belongs to the run's user,
                # not the request contextvar — background/automation
                # runs have no bound context, so their approvals
                # could never be resolved and always timed out.
                gate = create_approval_gate(approval_id, owner_id=user_id)
                # RZ-E (judge A3): read the before-content and
                # build the bounded diff at the gate, so the
                # inbox card and the run log show the real
                # change before Allow/Deny (secret excluded).
                file_change = None
                if fname in ("write_file", "edit_file"):
                    try:
                        from .tools.builtin import file_change_preview

                        file_change = await file_change_preview(
                            fname, fargs, owner_id=user_id)
                    except Exception:  # noqa: BLE001 — preview never blocks the gate
                        file_change = None
                try:
                    if db is not None:
                        # P3-3: the durable row carries the run id, so
                        # the permission inbox can list it after a
                        # restart even when the live gate is gone.
                        await record_approval_row(
                            db, approval_id, fname, fargs, run_id=run_id,
                            file_change=file_change)
                    yield AgentStep(kind="approval_needed",
                                    # RZ-G: step text embeds the
                                    # args — build it redacted so a
                                    # secret-file write's content
                                    # never enters the step/record.
                                    content=redact_secret_write_content(
                                        fname, fargs,
                                        f"Approval needed: {fname}({json.dumps(fargs)[:200]})")
                                            + (f" — {decision_summary_text(decision_record)}"
                                               if decision_record is not None else ""),
                                    tool_name=fname, tool_args=fargs,
                                    approval_id=approval_id,
                                    file_change=file_change)
                    outcome = await await_approval_gate(
                        gate, approval_id, db=db,
                        timeout=approval_timeout,
                        timeout_reason=f"Approval timed out after "
                                       f"{approval_timeout}s "
                                       "(not a refusal)")
                except (asyncio.CancelledError, GeneratorExit):
                    _approval_gates.pop(approval_id, None)
                    if db is not None:
                        with move_on_after(1, shield=True):
                            await transition_approval_row(db, approval_id, "cancelled", "The run stopped during review.")
                    raise
                if outcome["timed_out"]:
                    yield AgentStep(kind="error", content="No approval arrived in time for one "
                                    "step, so it was skipped. That "
                                    "is not a refusal.",
                                    approval_id=approval_id)
                    messages.append({
                        "role": "tool", "tool_call_id": _field(tc, "id", ""), "name": fname,
                        "content": json.dumps({"error": "Approval timed out (not a refusal). Tool skipped."}),
                    })
                    continue
                if not outcome["decision"]:
                    reason = outcome.get("reason") or "denied by user"
                    if db is not None:
                        await transition_approval_row(
                            db, approval_id, "denied", reason)
                    yield AgentStep(kind="tool_result",
                                    content=f"Denied by user: {reason}",
                                    tool_name=fname)
                    messages.append({
                        "role": "tool", "tool_call_id": _field(tc, "id", ""), "name": fname,
                        "content": json.dumps({"error": f"User denied this action: {reason}"}),
                    })
                    continue
                if db is not None:
                    await transition_approval_row(db, approval_id, "approved")
            # Design ownership: a project with a recorded owner may be
            # read or written only by that account. Check before the
            # tool runs so a denied write never touches the file, and
            # claim a legacy project for the writer after a successful
            # write. No owner in context (or no database) degrades to
            # the legacy behaviour instead of breaking the run.
            design_project_id = None
            design_owner_id = None
            if fname in ("read_file", "list_files", "write_file", "edit_file"):
                from .auth import tool_owner_id as _tool_owner_id
                from .design_ownership import (
                    can_access_design as _can_access_design,
                    claim_design_project as _claim_design_project,
                    design_project_id_from_path as _design_project_id,
                )
                design_project_id = _design_project_id(fargs.get("path"))
                design_owner_id = _tool_owner_id.get()
                if design_project_id and design_owner_id and db is not None:
                    if not await _can_access_design(db, design_project_id, design_owner_id):
                        detail = {"error": "Design belongs to another account"}
                        yield AgentStep(kind="tool_result",
                                        content="Denied: Design belongs to another account",
                                        tool_name=fname)
                        messages.append({
                            "role": "tool", "tool_call_id": _field(tc, "id", ""),
                            "name": fname,
                            "content": json.dumps(detail),
                        })
                        continue
            # P3-3 tool-call journal (exactly-once): claim before
            # executing, complete after. Active only when the loop
            # knows its run id and has a db session; a journal
            # failure degrades to unjournaled execution, never to a
            # blocked run (the journal is a safety net, not a gate).
            # A `completed` entry returns the stored result instead
            # of re-executing; a `started` entry (crash mid-call)
            # is reported as interrupted with an unknown result and
            # is NEVER re-executed blindly.
            tool_call_id = _field(tc, "id", "") or ""
            journal_entry_key: str | None = None
            journaled_result: dict | None = None
            journal_interrupted = False
            if run_id and tool_call_id and db is not None and user_id:
                journal_entry_key = journal_key(run_id, tool_call_id)
                try:
                    claim = await journal_claim(
                        db, key=journal_entry_key, run_id=run_id,
                        user_id=user_id, tool=fname, args=fargs)
                except Exception:  # noqa: BLE001 — journal never blocks
                    logger.warning("tool-call journal claim failed for %s",
                                   journal_entry_key, exc_info=True)
                    claim = {"first": True}
                    journal_entry_key = None
                # P18-AUTO-AGENT: a reused call id for a different
                # call claims under a derived key — complete THAT
                # row, never the first call's.
                if journal_entry_key is not None:
                    journal_entry_key = claim.get("key", journal_entry_key)
                if not claim.get("first", True):
                    if claim.get("status") == "completed" \
                            and claim.get("result_json"):
                        try:
                            journaled_result = json.loads(claim["result_json"])
                        except (ValueError, TypeError, RecursionError):
                            journaled_result = None
                    elif claim.get("status") != "completed":
                        journal_interrupted = True
            if journal_interrupted:
                detail = {"error": "Tool call was interrupted by an earlier "
                          "run (crash or reload); its result is unknown and "
                          "it was NOT re-executed."}
                yield AgentStep(kind="tool_result",
                                content="Tool call interrupted earlier; result "
                                        "unknown — not re-executed.",
                                tool_name=fname)
                messages.append({
                    "role": "tool", "tool_call_id": tool_call_id,
                    "name": fname, "content": json.dumps(detail),
                })
                storm = breaker.record_error()
                if storm is not None:
                    yield AgentStep(kind="error", content=storm)
                    return
                continue
            if journaled_result is not None:
                result = journaled_result
            else:
                yield AgentStep(kind="tool_call",
                                content=redact_secret_write_content(
                                    fname, fargs,
                                    f"{fname}({json.dumps(fargs)[:200]})"),
                                tool_name=fname, tool_args=fargs)
                # Phase 4 P4-E1 (D-P4-E1-2): snapshot the file BEFORE
                # its first edit in this run — only for the file-write
                # tools, only when the call will actually execute
                # (policy / approval / journal all passed above), and
                # only when the run has an id to hang the snapshot on.
                # Best-effort: a snapshot failure is logged and the
                # run continues — the edit is never blocked by it.
                if fname in ("write_file", "edit_file") and run_id \
                        and user_id and db is not None:
                    try:
                        from .run_file_snapshots import snapshot_before_edit  # noqa: PLC0415 — lazy: same import-at-call-time reason as the learnings block above

                        await snapshot_before_edit(
                            db, run_id=run_id, user_id=user_id,
                            path=str(fargs.get("path") or ""))
                    except Exception as exc:  # noqa: BLE001 — snapshot never breaks a run
                        logger.warning("file snapshot failed for %s: %s",
                                       fargs.get("path"), exc)
                result = await _execute_tool(fname, fargs)
                if journal_entry_key is not None and db is not None:
                    try:
                        await journal_complete(
                            db, key=journal_entry_key,
                            status=("failed" if isinstance(result, dict)
                                    and result.get("error") else "completed"),
                            result=result if isinstance(result, dict) else
                            {"result": str(result)[:500]})
                    except Exception:  # noqa: BLE001 — journal never blocks
                        logger.warning("tool-call journal complete failed for %s",
                                       journal_entry_key, exc_info=True)
            tools_executed += 1
            if fname not in _used_tools:
                _used_tools.append(fname)
            if fname in ("write_file", "edit_file") and result.get("ok"):
                path = fargs.get("path")
                if isinstance(path, str) and path:
                    touched_files.append(path)
                    # Phase 3 P3-15: blast radius right after the edit
                    # (D-P315-5) — cached graph only, best-effort; when
                    # there is nothing to show, no step is yielded.
                    try:
                        from .learnings import blast_radius_for_file, format_blast_radius  # noqa: PLC0415 — lazy: learnings import at call time keeps the loop importable without the store
                        br_text = format_blast_radius(
                            blast_radius_for_file(path))
                    except Exception as exc:  # noqa: BLE001 — never breaks a run
                        logger.warning("blast radius failed for %s: %s", path, exc)
                        br_text = ""
                    if br_text:
                        yield AgentStep(kind="blast_radius", content=br_text)
                if design_project_id and design_owner_id and db is not None:
                    from .design_ownership import claim_design_project as _claim_design_project
                    await _claim_design_project(db, design_project_id, design_owner_id)
            # Error-storm accounting: a tool result carrying an error
            # counts toward the storm; a clean result resets the streak.
            if isinstance(result, dict) and result.get("error"):
                storm = breaker.record_error()
                if storm is not None:
                    result_str = truncate_tool_result(result)
                    yield AgentStep(kind="tool_result", content=result_str,
                                    tool_name=fname)
                    messages.append({
                        "role": "tool", "tool_call_id": tool_call_id,
                        "name": fname, "content": result_str,
                    })
                    yield AgentStep(kind="error", content=storm)
                    return
            else:
                breaker.record_success()
            result_str = truncate_tool_result(result)
            yield AgentStep(kind="tool_result", content=result_str,
                            tool_name=fname)
            # SB-08: the model-bound copy is fenced untrusted data;
            # the step above keeps the raw result for the owner.
            from .prompt_injection import wrap_tool_result

            messages.append({
                "role": "tool",
                "tool_call_id": _field(tc, "id", ""),
                "name": fname,
                "content": wrap_tool_result(result_str, fname),
            })

        # P3-59: the turn's messages are checkpointed (tool results
        # included) so a restart mid-run can resume from here.
        await _checkpoint_conversation()

    step = _stop_report_step()
    if step is not None:
        yield step
    hold = await _decision_hold_step(last_text)
    if hold is not None:
        yield hold
        yield AgentStep(
            kind="error",
            content="These changes are held because they go "
                    "against something Sangam learned from "
                    "you before. Record an exception in "
                    "Learnings, then run again.")
        return
    yield AgentStep(kind="done", content="Reached max steps. Stopping.")


# P8-BIG-1: shell commands that can change files. Deliberately
# conservative in the safe direction for common mutators, while
# read-only inspection (ls, cat, grep, git status/diff/log) stays
# ungated. Unknown commands containing redirection count as writes.
_SHELL_WRITE_RE = re.compile(
    r"(>>?|\btee\b|\bsed\s+-[a-z]*i|\b(rm|mv|cp|mkdir|rmdir|touch|chmod|chown|ln|dd|truncate|install)\b"
    r"|\bgit\s+(commit|apply|checkout|restore|reset|stash|merge|rebase|pull|push|add|rm|mv)\b"
    r"|\b(pip|pip3|npm|yarn|pnpm|uv|cargo|apt|apt-get|brew)\s+(install|add|remove|uninstall|update|upgrade)\b"
    r"|\b(python3?|node|ruby|perl)\s+-c\b|\bmake\b(?!\s+(test|check|lint)\b)"
    r"|\b(tar|unzip|zip)\b.*\s-[a-z]*[xcu]|\bcurl\b.*\s-[a-z]*[oO]|\bwget\b)")


def _shell_command_may_write(tool_args: dict | None) -> bool:
    command = str((tool_args or {}).get("command") or "")
    if not command.strip():
        return True  # unknown shell use: gate rather than assume read-only
    return bool(_SHELL_WRITE_RE.search(command))


async def run_code_agent(task: str, model_id: str, db: Any, **kwargs):
    """P8-CODE-1 wrapper: pin tools to ``tool_root`` (worktree isolation)
    for the whole run, then restore. All other args pass through."""
    tool_root = kwargs.pop("tool_root", None)
    token = None
    if tool_root:
        from .tools.builtin import tool_root_override
        token = tool_root_override.set(str(tool_root))
    try:
        async for step in _run_code_agent_impl(task, model_id, db, **kwargs):
            yield step
    finally:
        if token is not None:
            from .tools.builtin import tool_root_override
            tool_root_override.reset(token)


async def _run_code_agent_impl(task: str, model_id: str, db: Any,
                         max_iterations: int = 12, tdd_mode: bool = False,
                         on_usage_detail: Any = None,
                         require_approval: list[str] | None = None,
                         user_id: str | None = None,
                         run_id: str | None = None,
                         max_tokens: int = 0,
                         error_storm_limit: int = 5,
                         project_id: str | None = None,
                         approval_policy: str = "default",
                         approval_timeout: float = 120.0,
                         # Phase 3 P3-37: pre-flight scan, threaded
                         # through to run_agent (off by default).
                         preflight: bool = False,
                         planned_writes: list[str] | None = None,
                         # Phase 3 P3-56: ponytail reuse-ladder mode
                         # (off/lite/full/ultra; off = current
                         # behaviour). When not off, the deterministic
                         # pre-check runs first and its rung decision
                         # is yielded as a recorded `reuse_ladder`
                         # step (D-P56-5), and the mode note joins the
                         # system prompt.
                         ponytail_mode: str = "off",
                         workspace_root: Any = None,
                         # Phase 4 P4-E1 (D-P4-E1-7): save the P3-59
                         # conversation checkpoint per turn, so the
                         # run-detail conversation restore has a
                         # checkpoint to rewind. Off by default.
                         persist_conversation: bool = False,
                         # Phase 4 P4-E3: the test gate's command
                         # timeout (injectable for tests; the route
                         # uses the default).
                         test_timeout_s: float = 300.0,
                         # P8-CODE-1: Ask/Plan/Bypass + monorepo scope.
                         permission_mode: str = "ask",
                         scope: str = ""):
    """Code Agent loop (tab). Yields AgentStep events.

    Phase 3 P3-16: ``approval_policy`` / ``approval_timeout`` thread
    through to ``run_agent`` (previously the loop always ran the
    default policy). Crew workers pass ``"automatic"`` — the crew start
    is the authorization — while the shell-guard block tier still
    denies destructive commands under any policy.
    Phase 3 P3-15: ``project_id`` scopes learnings injection.
    Phase 4 P4-E3 (G-05): the test gate. After the loop, when the run
    edited files and the caller supplied a workspace root, the
    workspace's declared test command runs and its result is yielded
    as a ``test_gate`` step in the run record. A failure feeds back
    into exactly one fix iteration and one re-run; a run that is
    still failing after that ends ``error``, never ``done``. A run
    with no declared command yields an ``untested`` test_gate step
    and is done as "done, untested" — never a faked pass. A run that
    ended in error / denied / cancelled, or that made no edits, gets
    no gate: the gate proves edits, it does not re-decide the loop.
    """
    from .permission_policy import DEFAULT_APPROVAL_TOOLS

    ponytail_mode = ponytail.validate_ponytail_mode(ponytail_mode)
    if ponytail_mode != "off":
        _decision = ponytail.ladder_precheck(task, workspace_root)
        yield AgentStep(
            kind="reuse_ladder",
            content=ponytail.ladder_step_content(ponytail_mode, _decision),
            tool_args={"mode": ponytail_mode,
                       "rung": _decision.get("rung"),
                       "rung_name": _decision.get("name"),
                       "needs_test": bool(_decision.get("needs_test")),
                       "evidence": _decision.get("evidence") or "",
                       "rejected_rung": _decision.get("rejected_rung")})

    approval_tools = sorted(DEFAULT_APPROVAL_TOOLS.union(require_approval or []))
    # P8-CODE-1 Ask/Plan/Bypass. Unknown mode is a hard error step,
    # never a silent downgrade to Ask.
    permission_mode = (permission_mode or "ask").strip().lower()
    if permission_mode not in PERMISSION_MODES:
        yield AgentStep(kind="error", content=(
            "That permission choice is not supported, so "
            "this run did not start. Choose ask first, plan "
            "only, accept edits, automatic or no asking."))
        return
    if permission_mode == "bypass" and approval_policy == "default":
        approval_policy = "automatic"
    run_tools = PLAN_MODE_TOOLS if permission_mode == "plan" else CODE_AGENT_TOOLS
    extra = ""
    if permission_mode == "plan":
        extra = ("PLAN MODE: explore read-only and produce a written plan "
                 "(files to change, steps, tests, risks). Do NOT edit "
                 "anything — write tools are unavailable in this run. "
                 # P17-PLAN: the plan is parsed into annotatable steps,
                 # so ask for the exact shape the parser prefers.
                 "End your answer with a '## Plan' heading followed by "
                 "the steps as a numbered list, one step per line, "
                 "each step a single concrete action. The user will "
                 "review, edit, comment on, or skip individual steps "
                 "before anything is built.")
    elif permission_mode == "accept-edits":
        extra = ("ACCEPT-EDITS MODE: workspace file edits are "
                 "auto-approved; commands, code execution and commits "
                 "still ask. Protected paths still ask.")
    elif permission_mode == "auto":
        extra = ("AUTO MODE: a conservative classifier auto-approves "
                 "workspace edits, read-only commands and test runs; "
                 "everything else still asks. Blocked actions are "
                 "still refused.")
    elif permission_mode == "bypass":
        extra = ("BYPASS MODE: the user opted out of per-action approval "
                 "for this run. Destructive/blocked actions are still "
                 "refused. Be extra careful and report every change.")
    if scope:
        extra = (extra + f"\nSCOPE: work only inside '{scope}/' "
                 "(monorepo scope). Changes outside it fail the review "
                 "gate.").strip()
    if tdd_mode and permission_mode != "plan":
        extra = (extra + "\n" + "TDD MODE: Write a failing test FIRST (RED), then implement "
                 "until it passes (GREEN), then refactor. Show test evidence.")
    if ponytail_mode != "off":
        extra = (extra + "\n" + ponytail.mode_prompt_note(ponytail_mode)).strip()
    # Phase 4 P4-E3: hold the terminal step back — the gate runs
    # between the loop's last word and the run's "done", so the
    # record carries test evidence BEFORE "done". A mid-loop error
    # step does not end the loop (the loop can continue past it),
    # so completion is "an answer or a max-steps done was seen",
    # not "no error step appeared".
    edited = False
    final_answer: str | None = None
    terminal_done: str | None = None
    async for step in run_agent(
        task, model_id, db,
        user_id=user_id,
        tool_names=run_tools,
        system_prompt=CODE_AGENT_SYSTEM,
        max_iterations=max_iterations,
        extra_system=extra,
        require_approval=approval_tools,
        on_usage_detail=on_usage_detail,
        run_id=run_id,
        max_tokens=max_tokens,
        error_storm_limit=error_storm_limit,
        project_id=project_id,
        approval_policy=approval_policy,
        approval_timeout=approval_timeout,
        include_dynamic_tools=permission_mode != "plan",
        # Phase 3 P3-37: pre-flight scan, threaded through.
        preflight=preflight,
        planned_writes=planned_writes,
        # Phase 4 P4-E1 (D-P4-E1-7): checkpoint the conversation so
        # the run-detail restore can rewind it.
        persist_conversation=persist_conversation,
        permission_mode=permission_mode,
    ):
        if step.kind == "answer":
            final_answer = step.content
        elif step.kind == "done":
            terminal_done = step.content
        else:
            if step.kind == "tool_call" and (
                    step.tool_name in ("write_file", "edit_file", "execute_code")
                    or (step.tool_name == "run_bash"
                        and _shell_command_may_write(step.tool_args))):
                # P8-BIG-1: shell/code execution can write files too —
                # a mutating shell command gates like an edit, while a
                # read-only one (ls/cat/grep) does not.
                edited = True
            yield step
    if final_answer is None and terminal_done is None:
        # The loop ended in error / denied / cancelled (or empty):
        # its terminal step already streamed, and the gate does not
        # re-decide a run the loop did not finish.
        return
    done_content = (final_answer if final_answer is not None
                    else terminal_done or "Done.")
    guarantee = ""
    if edited and workspace_root is None:
        # P8-BIG-1: edits with no workspace to test in must not finish
        # silently ungated — record the honest untested verdict.
        yield AgentStep(
            kind="test_gate",
            content=("Test gate: untested — this run changed files but "
                     "no workspace was attached, so no tests could run."),
            tool_args={"command": "", "source": "", "status": "untested",
                       "attempt": 1, "exit_code": None, "passed": False,
                       "reason": "no_workspace"})
        guarantee = "Tests: not run — no workspace was attached to this run."
    if edited and workspace_root is not None:
        gate_outcome: dict[str, bool] = {}
        async for gate_step in _run_test_gate(
                task=task, model_id=model_id, db=db, user_id=user_id,
                run_id=run_id, max_tokens=max_tokens,
                project_id=project_id,
                approval_policy=approval_policy,
                approval_timeout=approval_timeout,
                approval_tools=approval_tools,
                on_usage_detail=on_usage_detail,
                max_iterations=max_iterations,
                workspace_root=workspace_root,
                test_timeout_s=test_timeout_s,
                outcome=gate_outcome):
            yield gate_step
        if not gate_outcome.get("ok"):
            # The gate already yielded its evidence + the error step;
            # the run is not done.
            return
        guarantee = str(gate_outcome.get("guarantee") or "")
    # P8-CODE-1 guarantee/review gate: deterministic review of the
    # working-tree diff after the test gate. Blocking findings (secret,
    # conflict marker, protected config, out-of-scope file) end the run
    # as error — "done" is never claimed over them. Plan mode edits
    # nothing, so it gets no gate (and no fake pass).
    if edited and workspace_root is not None and permission_mode != "plan":
        try:
            from .code_workspace import review_gate as _review_gate
            _review = _review_gate(workspace_root, scope=scope)
        except Exception as exc:  # noqa: BLE001 — gate failure is reported, not hidden
            _review = {"status": "error", "findings": [],
                       "files_changed": 0, "reason": str(exc)}
        if _review["status"] == "failed":
            _lines = "\n".join(
                f"- {f['kind']}: {f['path']} — {f['detail']}"
                for f in _review["findings"][:20])
            yield AgentStep(
                kind="review_gate",
                content=f"Review gate: FAILED\n{_lines}",
                tool_args={"status": "failed",
                           "findings": _review["findings"][:20],
                           "files_changed": _review["files_changed"]})
            yield AgentStep(
                kind="error",
                content=("Review gate failed — the run is not marked done. "
                         "Fix the findings above and re-run."))
            return
        yield AgentStep(
            kind="review_gate",
            content=(f"Review gate: {_review['status']} "
                     f"({_review['files_changed']} file(s) changed"
                     + (f", branch {_review.get('branch')}" if _review.get("branch") else "")
                     + ")."),
            tool_args={"status": _review["status"], "findings": [],
                       "files_changed": _review["files_changed"]})
        _review_line = (f"Review: {_review['status']} "
                        f"({_review['files_changed']} file(s) changed).")
        guarantee = f"{guarantee} {_review_line}".strip() if guarantee else _review_line
    # Map 'answer' to 'done' for the code-agent UI — only now, with
    # the gate evidence (or its honest absence) already recorded.
    # P8-BIG-1: the done message itself states the test outcome, so
    # "done" can never quietly imply "tested".
    if guarantee:
        done_content = f"{done_content}\n\n{guarantee}"
    # P17-PLAN: a plan-mode answer becomes annotatable steps. The
    # `plan` step is recorded on the run (run_history) so the decide
    # endpoint can verify ownership and apply the decision exactly
    # once; no parseable list means no plan step — the written plan
    # above still stands, honestly unannotatable.
    if permission_mode == "plan" and final_answer:
        plan_steps = parse_plan_steps(final_answer)
        if plan_steps:
            yield AgentStep(
                kind="plan",
                content=(f"Plan ready — {len(plan_steps)} step(s) to "
                         "review. Edit, comment on, or skip any step, "
                         "then approve to build it."),
                tool_args={"steps": plan_steps, "task": task,
                           "run_id": run_id or ""})
    yield AgentStep(kind="done", content=done_content)


async def _run_test_gate(*, task: str, model_id: str, db: Any,
                         user_id: str | None, run_id: str | None,
                         max_tokens: int, project_id: str | None,
                         approval_policy: str, approval_timeout: float,
                         approval_tools: list[str], on_usage_detail: Any,
                         max_iterations: int, workspace_root: Any,
                         test_timeout_s: float,
                         outcome: dict[str, bool]) -> Any:
    """Run the P4-E3 test gate; yield its steps.

    Sets ``outcome["ok"]`` (an async generator cannot return a
    value): True when the run may be marked "done", False when the
    gate already ended the run with an error step. One failing
    result gets exactly one fix iteration (a fresh ``run_agent``
    turn, max 6 iterations, fed the failing output) and one
    re-run. The fix turn's terminal steps are yielded as ``answer``
    / ``thought`` — never ``done`` / ``error`` — so a fix attempt
    cannot mark the run done early or poison a run the re-run then
    passes.
    """
    declared = discover_test_command(workspace_root)
    if declared is None:
        yield AgentStep(
            kind="test_gate",
            content=test_gate_content("", "", None, 1),
            tool_args=test_gate_tool_args("", "", None, 1))
        outcome["ok"] = True
        outcome["guarantee"] = ("Tests: not run — this workspace declares "
                                "no test command.")
        return
    command = declared["command"]
    source = declared["source"]
    result = await run_test_command(command, workspace_root,
                                    timeout_s=test_timeout_s)
    yield AgentStep(
        kind="test_gate",
        content=test_gate_content(command, source, result, 1),
        tool_args=test_gate_tool_args(command, source, result, 1))
    status = test_gate_status(result)
    if status == "passed":
        outcome["ok"] = True
        outcome["guarantee"] = f"Tests: passed (`{command}`, {source})."
        return
    if status == "error":
        yield AgentStep(
            kind="error",
            content=("Test gate could not run the declared test command "
                     f"`{command}` ({source}): "
                     f"{result.get('output') or 'no output'}. The run is "
                     "not marked done — the tests produced no verdict."))
        outcome["ok"] = False
        return
    # Failed: one fix iteration, then one re-run.
    fix_task = format_fix_task(task, command, source, result)
    async for step in run_agent(
            fix_task, model_id, db,
            user_id=user_id,
            tool_names=CODE_AGENT_TOOLS,
            system_prompt=CODE_AGENT_SYSTEM,
            max_iterations=min(max_iterations, 6),
            extra_system="",
            require_approval=approval_tools,
            on_usage_detail=on_usage_detail,
            run_id=run_id,
            max_tokens=max_tokens,
            project_id=project_id,
            approval_policy=approval_policy,
            approval_timeout=approval_timeout):
        if step.kind == "answer":
            yield AgentStep(kind="answer", content=step.content)
        elif step.kind in ("done", "error", "denied", "cancelled"):
            yield AgentStep(kind="thought", content=step.content)
        else:
            yield step
    rerun = await run_test_command(command, workspace_root,
                                   timeout_s=test_timeout_s)
    yield AgentStep(
        kind="test_gate",
        content=test_gate_content(command, source, rerun, 2),
        tool_args=test_gate_tool_args(command, source, rerun, 2))
    if test_gate_status(rerun) == "passed":
        outcome["ok"] = True
        outcome["guarantee"] = (f"Tests: passed after one fix iteration "
                                f"(`{command}`, {source}).")
        return
    yield AgentStep(
        kind="error",
        content=("Tests still failing after one fix iteration: "
                 f"`{command}` ({source}). The run is not marked done "
                 "— fix the failing tests and re-run."))
    outcome["ok"] = False



def _lifecycle_plan_step(final_answer: str, stage_output: str, *,
                         task: str, run_id: str | None,
                         ) -> tuple[list[dict], AgentStep | None]:
    """P18-PLAN: annotatable steps from the plan stage, if parseable.

    No parseable list means no plan step — the written plan stands,
    honestly unannotatable. ``surface`` keeps the code-agent tab
    from reopening its post-run card for a lifecycle plan (it is
    decided at the build gate instead).
    """
    steps = parse_plan_steps(final_answer) or parse_plan_steps(stage_output)
    if not steps:
        return [], None
    return steps, AgentStep(
        kind="plan",
        content=(f"Plan ready — {len(steps)} step(s). Gate the "
                 "build stage to edit, comment on, or skip steps "
                 "before building."),
        tool_args={"steps": steps, "task": task,
                   "run_id": run_id or "", "stage": "plan",
                   "surface": "lifecycle"},
        stage="plan", stage_status="completed")

# ------------------------------------------------- Phase 3 P3-4: lifecycle
async def _open_stage_gate(*, stage_id: str, run_id: str | None,  # noqa: PLR0913 — one gate, all fields named
                           user_id: str | None, db: Any,
                           previous_output: str | None,
                           plan_steps: list[dict] | None = None,
                           ) -> tuple[str, dict]:
    """Create a stage gate: the live gate + the durable inbox row.

    Returns ``(approval_id, gate)``. The row is the P3-3
    ``AgentApproval`` row (tool ``"stage_gate"``) — the board's gate
    panel and the "Needs you" inbox read the same row. P18-PLAN: the
    build gate also carries the plan stage's annotatable steps, so
    the decide endpoint can apply edit/comment/skip against the
    recorded steps (never client-supplied step text).
    """
    approval_id = f"appr-{uuid.uuid4().hex[:12]}"
    gate = create_approval_gate(approval_id, owner_id=user_id)
    await record_stage_gate_row(
        db, approval_id, run_id=run_id, stage=stage_id,
        reason=gate_reason(stage_id), previous_output=previous_output,
        plan_steps=plan_steps)
    return approval_id, gate


async def _await_stage_gate_decision(*, approval_id: str, gate: dict,
                                     db: Any, run_id: str | None,
                                     gate_poll_interval_s: float) -> dict:
    """Wait out a stage gate and record its outcome on the row.

    Returns the outcome dict (``decision`` / ``edited_instruction`` /
    ``reason``). A disconnect while waiting transitions the row to
    ``cancelled`` and re-raises, mirroring the tool-gate path. The
    row transition here uses the same reason the decide endpoint
    used, so the edit marker survives a live wake.
    """
    try:
        outcome = await wait_for_stage_gate(
            gate, approval_id, db=db, run_id=run_id,
            check_interval_s=gate_poll_interval_s)
    except (asyncio.CancelledError, GeneratorExit):
        _approval_gates.pop(approval_id, None)
        if db is not None:
            with move_on_after(1, shield=True):
                await transition_approval_row(
                    db, approval_id, "cancelled",
                    "The run stopped during review.")
        raise
    finally:
        _approval_gates.pop(approval_id, None)
    if db is not None:
        row_reason = outcome.get("reason")
        if outcome["decision"] == "approved" and outcome.get("edited_instruction"):
            row_reason = EDITED_PREFIX + outcome["edited_instruction"]
        await transition_approval_row(
            db, approval_id, outcome["decision"], row_reason)
    return outcome


def _plan_tasks_from_output(output: str) -> list[str]:
    """Listable plan tasks from a plan stage's output (best-effort).

    Lines starting with a number or "- " become tasks; a plan with
    no listable lines still records as one "carry out the plan" task
    rather than vanishing.
    """
    lines = [ln.strip() for ln in output.splitlines() if ln.strip()]
    items = []
    for ln in lines:
        stripped = re.sub(r"^(\d+[.)]|[-*])\s+", "", ln)
        if stripped and stripped != ln:
            items.append(stripped[:200])
    if not items and lines:
        items = ["Carry out the plan as written"]
    return items[:25]


def _lifecycle_summary_step(lifecycle: Any, plan_graph: Any) -> AgentStep:
    """The final ``done`` step: per-stage statuses + the plan note."""
    summary = lifecycle.finish()
    plan_note = ""
    if plan_graph is not None:
        plan_note = (f" Plan tasks: {len(plan_graph.tasks)} "
                     f"({sum(1 for t in plan_graph.tasks.values() if t.status == 'done')} done).")
    return AgentStep(
        kind="done",
        content=("Lifecycle finished: "
                 + ", ".join(f"{s['id']}={s['status']}"
                             for s in summary["stages"])
                 + f".{plan_note}"),
    )


def _gate_terminal_step(outcome: dict, stage_id: str) -> AgentStep | None:
    """The terminal step for a denied / cancelled gate, else None.

    A denied gate ends the run as denied; a run cancelled while
    waiting ends as cancelled. Any other outcome means continue.
    """
    decision = outcome["decision"]
    if decision == "denied":
        return AgentStep(
            kind="denied",
            content=f"Run stopped at the {stage_id} gate — denied by user"
                    + (f": {outcome.get('reason')}"
                       if outcome.get("reason") else ""))
    if decision == "cancelled":
        return AgentStep(
            kind="cancelled",
            content=f"Run stopped at the {stage_id} gate — "
                    f"{outcome.get('reason') or 'cancelled'}")
    return None


async def run_lifecycle_agent(task: str, model_id: str, db: Any,  # noqa: PLR0915 — one linear stage loop + the P3-37 review gate; splitting would scatter the stage state
                              max_iterations_per_stage: int = 4,
                              skip_stages: list[str] | None = None,
                              on_usage_detail: Any = None,
                              require_approval: list[str] | None = None,
                              user_id: str | None = None,
                              run_id: str | None = None,
                              approval_gates: list[str] | None = None,
                              gate_poll_interval_s: float = 5.0,
                              # Phase 3 P3-37: opt-in fresh-context
                              # review after the build stage (off by
                              # default) + opt-in pre-flight scan.
                              # ``fresh_review_runner`` is an injectable
                              # ``run_review_agent``-shaped runner.
                              fresh_review: bool = False,
                              preflight: bool = False,
                              planned_writes: list[str] | None = None,
                              fresh_review_runner: Any = None,
                              # Phase 4 P4-E1 (D-P4-E1-7): save the
                              # P3-59 conversation checkpoint per turn,
                              # so the run-detail conversation restore
                              # has a checkpoint to rewind. Off by
                              # default.
                              persist_conversation: bool = False):
    """Run a task through the agent-run lifecycle (opt-in).

    One bounded ``run_agent`` turn per enabled stage, in lifecycle
    order, each guided by that stage's prompt and carrying the recorded
    outputs of the stages before it as context. Yields ``stage`` steps
    (started / completed / skipped) plus the underlying loop steps, and
    a final ``done`` step with the lifecycle summary. A stage whose turn
    ends in error records "(no output recorded)" for that stage and the
    lifecycle continues to the next stage — a failed stage is recorded,
    never silently dropped. Skipped stages cost no model call.

    P3-11 approval gates: ``approval_gates`` names stages to pause
    BEFORE (a stage-gate approval in the P3-3 inbox — the same durable
    ``AgentApproval`` row, the same decide endpoint; no second inbox).
    The pause yields an ``approval_needed`` step (so the run board
    derives the wait from the step records too) and waits on the live
    gate, re-checking the durable row every ``gate_poll_interval_s``
    so an out-of-band decision or a run cancelled via the API is
    honoured. Approve continues the stage (an ``edited_instruction``
    supplied with the approval is passed in as reviewer direction);
    deny yields a ``denied`` step and ends the run; a cancel while
    waiting yields a ``cancelled`` step. ``run_id`` ties the run's
    tool approvals to its durable record (P3-3 inbox attribution —
    lifecycle runs previously had no run link at all).

    P3-37 fresh-context review: when ``fresh_review`` is set, a
    reviewer run with ONLY the task + the build stage's changed files
    + the build output runs after the build stage (before test). Its
    verdict is yielded as a ``kind="review"`` step; a ``block``
    verdict yields an error step and ends the run — the run is never
    marked done. An ``unknown`` verdict (the reviewer never stated
    one) never blocks.
    """
    from .agent_runtime.lifecycle import (
        RunLifecycle, stage_prompt,
    )
    from .agent_runtime.orchestration import TaskGraph

    gates = set(approval_gates or [])
    # P3-37: opt-in pre-flight scan, before any stage runs. A block
    # yields one error step and the lifecycle never starts.
    if preflight:
        from .enforced_loop import format_preflight_findings, preflight_scan  # noqa: PLC0415 — lazy
        _scan = preflight_scan(task, tool_names=list(CODE_AGENT_TOOLS),
                               planned_writes=planned_writes)
        if _scan["blocked"]:
            yield AgentStep(kind="error", content=(
                "Pre-flight scan blocked this run:\n"
                + format_preflight_findings(_scan)))
            return
        if _scan["findings"]:
            yield AgentStep(kind="thought", content=(
                "Pre-flight scan warnings:\n"
                + format_preflight_findings(_scan)))
    lifecycle = RunLifecycle(skip_stages=skip_stages)
    first = lifecycle.start()
    yield AgentStep(kind="stage", content=f"Lifecycle started: {first.id}",
                    stage=first.id, stage_status="started")
    for skipped in lifecycle.stages:
        if skipped.status == "skipped":
            yield AgentStep(kind="stage",
                            content=f"Stage skipped: {skipped.id} ({skipped.skip_reason})",
                            stage=skipped.id, stage_status="skipped")
    from .permission_policy import DEFAULT_APPROVAL_TOOLS

    approval_tools = sorted(DEFAULT_APPROVAL_TOOLS.union(require_approval or []))
    context: list[str] = []
    plan_graph: TaskGraph | None = None
    # P18-PLAN: annotatable steps from the plan stage, carried to
    # the build gate (when gated) for edit/comment/skip.
    lifecycle_plan_steps: list[dict] = []
    # P3-37: files the build stage wrote, for the fresh-context
    # reviewer (the reviewer's input is this list + the build output,
    # never the build conversation).
    build_changed_files: list[str] = []
    while True:
        current = lifecycle.current
        if current is None:
            break
        stage_id = current.id
        # P3-11: approval gate — pause BEFORE a gated stage. The
        # gate is the P3-3 approval row (tool "stage_gate") + the
        # live gate; the board and the inbox decide it through the
        # same endpoint.
        edit_note = ""
        if stage_id in gates:
            gate_plan_steps = lifecycle_plan_steps \
                if stage_id == "build" and lifecycle_plan_steps else None
            approval_id, gate = await _open_stage_gate(
                stage_id=stage_id, run_id=run_id, user_id=user_id,
                db=db, previous_output=context[-1][1] if context else None,
                plan_steps=gate_plan_steps)
            yield AgentStep(
                kind="approval_needed",
                content=f"Approval gate before the {stage_id} stage: "
                        f"{gate_reason(stage_id)}",
                tool_name="stage_gate",
                tool_args={"stage": stage_id,
                           **({"plan_steps": gate_plan_steps}
                              if gate_plan_steps else {})},
                approval_id=approval_id,
                stage=stage_id, stage_status="waiting")
            outcome = await _await_stage_gate_decision(
                approval_id=approval_id, gate=gate, db=db, run_id=run_id,
                gate_poll_interval_s=gate_poll_interval_s)
            terminal = _gate_terminal_step(outcome, stage_id)
            if terminal is not None:
                yield terminal
                return
            if outcome.get("edited_instruction"):
                edit_note = (
                    f"\n\nReviewer direction before the {stage_id} "
                    f"stage: {outcome['edited_instruction']}")
        if stage_id != first.id:
            yield AgentStep(kind="stage", content=f"Stage started: {stage_id}",
                            stage=stage_id, stage_status="started")
        stage_task = (
            f"{stage_prompt(stage_id)}\n\nTask: {task}\n"
            + ("\n".join(f"Earlier stage — {title}: {output}"
                         for title, output in context)
               if context else "")
            + edit_note
        )
        extra = ""
        if stage_id == "test":
            extra = ("TDD MODE: Write a failing test FIRST (RED), then "
                     "implement until it passes (GREEN), then refactor. "
                     "Show test evidence.")
        final_answer = ""
        async for step in run_agent(
            stage_task, model_id, db,
            user_id=user_id,
            tool_names=CODE_AGENT_TOOLS,
            system_prompt=CODE_AGENT_SYSTEM,
            max_iterations=max_iterations_per_stage,
            extra_system=extra,
            require_approval=approval_tools,
            on_usage_detail=on_usage_detail,
            # P3-11: the run link, so this stage's tool approvals
            # appear in the P3-3 inbox (lifecycle runs had none).
            run_id=run_id,
            # Phase 4 P4-E1 (D-P4-E1-7): checkpoint the conversation
            # so the run-detail restore can rewind it.
            persist_conversation=persist_conversation,
        ):
            # P3-37: collect the build stage's writes for the
            # fresh-context reviewer.
            if (stage_id == "build" and step.kind == "tool_call"
                    and step.tool_name in ("write_file", "edit_file")):
                _path = (step.tool_args or {}).get("path")
                if _path and str(_path) not in build_changed_files:
                    build_changed_files.append(str(_path))
            if step.kind == "answer":
                final_answer = step.content
                yield AgentStep(kind="done", content=step.content)
            elif step.kind == "error" and not final_answer:
                final_answer = ""
                yield step
            else:
                yield step
        completed = lifecycle.complete_stage(stage_id, final_answer)
        context.append((completed.id, completed.output))
        if stage_id == "plan":
            # The plan stage's output lists tasks; track them in the
            # task graph so the run carries the plan shape.
            plan_graph = TaskGraph([
                {"id": f"task-{i + 1}", "title": t}
                for i, t in enumerate(
                    _plan_tasks_from_output(completed.output))])
            # P18-PLAN: parse the plan into annotatable steps (the
            # same parser as code-agent plan mode). The `plan` step
            # records them on the run; the build gate carries them
            # for edit/comment/skip. No parseable list means no plan
            # step — the written plan stands, honestly unannotatable.
            # ``surface`` keeps the code-agent tab from reopening its
            # post-run card for a lifecycle plan (decided at the gate).
            lifecycle_plan_steps, plan_step = _lifecycle_plan_step(
                final_answer, completed.output, task=task, run_id=run_id)
            if plan_step is not None:
                yield plan_step
        yield AgentStep(kind="stage",
                        content=f"Stage completed: {stage_id} — {completed.output[:500]}",
                        stage=stage_id, stage_status="completed")
        # P3-37: fresh-context review, after build, before test. The
        # reviewer sees only the task + changed files + build output.
        # A block verdict ends the run here — it is never marked done.
        if stage_id == "build" and fresh_review:
            from .enforced_loop import (  # noqa: PLC0415 — lazy
                fresh_review_blocks,
                review_step_content,
                run_fresh_context_review,
            )
            _review = await run_fresh_context_review(
                task, build_changed_files, completed.output,
                model_id=model_id, db=db, user_id=user_id,
                require_approval=approval_tools,
                on_usage_detail=on_usage_detail,
                review_runner=fresh_review_runner)
            yield AgentStep(
                kind="review", content=review_step_content(_review),
                tool_args={"verdict": _review["verdict"],
                           "findings": _review["findings"],
                           "reviewer": "fresh-context"})
            if fresh_review_blocks(_review["verdict"]):
                yield AgentStep(kind="error", content=(
                    "Fresh-context review blocked this run: "
                    + "; ".join(
                        f"{f['severity']}: {f['text']}"
                        for f in _review["findings"][:3])))
                return
    yield _lifecycle_summary_step(lifecycle, plan_graph)


async def run_review_agent(task: str, model_id: str, db: Any,
                           max_iterations: int = 8,
                           on_usage_detail: Any = None,
                           require_approval: list[str] | None = None,
                           user_id: str | None = None,
                           # Phase 3 P3-60: optional unified diff for the
                           # deterministic surgical-changes flag (D-P60-3).
                           # When absent, the review prompt still carries
                           # the surgical rule — only the deterministic
                           # flag step is skipped, never the rule.
                           diff_text: str | None = None):
    """Review a change (P3-4 review mode): reads the touched code, not just the diff.

    Findings carry what the code does, what goes wrong, the fix, and
    what happens if skipped, severity-ranked with critical blocking.
    """
    from .agent_runtime.behaviour_contract import (  # noqa: PLC0415 — lazy: keeps the loop importable without the contract module
        SURGICAL_REVIEW_RULE,
        flag_untraced_lines,
        format_surgical_review,
    )
    from .permission_policy import DEFAULT_APPROVAL_TOOLS

    approval_tools = sorted(DEFAULT_APPROVAL_TOOLS.union(require_approval or []))
    async for step in run_agent(
        task, model_id, db,
        user_id=user_id,
        tool_names=CODE_AGENT_TOOLS,
        system_prompt=REVIEW_SYSTEM,
        max_iterations=max_iterations,
        require_approval=approval_tools,
        on_usage_detail=on_usage_detail,
        extra_system=SURGICAL_REVIEW_RULE,
    ):
        if step.kind == "answer":
            yield AgentStep(kind="done", content=step.content)
        else:
            yield step
    # P3-60 surgical flag: deterministic, over the supplied diff only.
    # A flagged line is surfaced for a human to judge — it never
    # reverts anything and never changes the run status.
    if diff_text:
        result = flag_untraced_lines(task, diff_text)
        yield AgentStep(
            kind="review",
            content=format_surgical_review(result),
            tool_args={"reviewer": "surgical",
                       "flags": result["flags"],
                       "checked_lines": result["checked"]})


async def run_audit_agent(task: str, model_id: str, db: Any,
                          max_iterations: int = 8,
                          on_usage_detail: Any = None,
                          require_approval: list[str] | None = None,
                          user_id: str | None = None):
    """Audit the whole workspace (P3-4 audit mode): findings most-important-first."""
    from .permission_policy import DEFAULT_APPROVAL_TOOLS

    approval_tools = sorted(DEFAULT_APPROVAL_TOOLS.union(require_approval or []))
    async for step in run_agent(
        task, model_id, db,
        user_id=user_id,
        tool_names=CODE_AGENT_TOOLS,
        system_prompt=AUDIT_SYSTEM,
        max_iterations=max_iterations,
        require_approval=approval_tools,
        on_usage_detail=on_usage_detail,
    ):
        if step.kind == "answer":
            yield AgentStep(kind="done", content=step.content)
        else:
            yield step


# --------------------------------------------------------------------------
# Phase 3 P3-56: ponytail review / audit actions (D-P56-6)
# --------------------------------------------------------------------------

def _ponytail_verdict(text: str) -> str:
    """The review verdict stated in the model text (unknown when unstated)."""
    lowered = (text or "").lower()
    if "approve with fixes" in lowered or "approve-with-fixes" in lowered:
        return "approve-with-fixes"
    if "block" in lowered:
        return "block"
    if "approve" in lowered:
        return "approve"
    return "unknown"


async def run_ponytail_review_agent(task: str, model_id: str, db: Any,  # noqa: PLR0913, PLR0917 — same 7-arg runner shape as run_review_agent/run_audit_agent
                                    max_iterations: int = 8,
                                    on_usage_detail: Any = None,
                                    require_approval: list[str] | None = None,
                                    user_id: str | None = None):
    """`/ponytail-review`: review a change as the senior dev who gets paged.

    Reuses the P3-4 review machinery (``run_review_agent`` — reads the
    code the change touches, not just the diff) and adds the ponytail
    shape: the model's answer is parsed into structured findings
    (what / what goes wrong / fix / what happens if skipped, ranked
    most-important-first) and yielded as a recorded ``review`` step
    (``reviewer: ponytail``). When the text carries no labelled
    findings the step says so honestly instead of inventing any.
    """
    answer = ""
    async for step in run_review_agent(
            task, model_id, db, max_iterations=max_iterations,
            on_usage_detail=on_usage_detail,
            require_approval=require_approval, user_id=user_id):
        if step.kind == "done":
            answer = step.content
        yield step
    findings = ponytail.parse_review_findings(answer)
    yield AgentStep(
        kind="review",
        content=ponytail.format_ponytail_review(
            findings, _ponytail_verdict(answer)),
        tool_args={"verdict": _ponytail_verdict(answer),
                   "findings": findings, "reviewer": "ponytail"})


async def run_ponytail_audit_agent(task: str, model_id: str, db: Any,  # noqa: PLR0913, PLR0917 — same 7-arg runner shape as run_review_agent/run_audit_agent
                                   max_iterations: int = 8,
                                   on_usage_detail: Any = None,
                                   require_approval: list[str] | None = None,
                                   user_id: str | None = None):
    """`/ponytail-audit`: whole-repo version of the review, ranked first.

    Reuses the P3-4 audit machinery (``run_audit_agent``) and adds the
    same structured ``review`` step (``reviewer: ponytail-audit``)
    plus the audit's short verdict — the fixes of the three most
    important findings, in order.
    """
    answer = ""
    async for step in run_audit_agent(
            task, model_id, db, max_iterations=max_iterations,
            on_usage_detail=on_usage_detail,
            require_approval=require_approval, user_id=user_id):
        if step.kind == "done":
            answer = step.content
        yield step
    findings = ponytail.parse_review_findings(answer)
    content = ponytail.format_ponytail_review(
        findings, _ponytail_verdict(answer))
    top = ponytail.audit_top_actions(findings)
    if top:
        content += "\nTop actions:\n" + "\n".join(
            f"{i + 1}. {action}" for i, action in enumerate(top))
    yield AgentStep(
        kind="review", content=content,
        tool_args={"verdict": _ponytail_verdict(answer),
                   "findings": findings, "reviewer": "ponytail-audit",
                   "top_actions": top})
