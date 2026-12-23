"""effect_kernel.py — SAFE-0 Batch 1 effect/approval kernel (SB-01).

One place that answers, effect-first and fail-closed:

* What kind of effect is this tool call / workflow definition?
  Delete, publish, spend and send are the never-Always floor:
  blanket ``allow_always`` / ``automatic`` policies must never
  cover them, on any surface (standing law, STEP0_TK1_DEFINITIONS).
* What exactly would happen? A server-computed, redacted summary
  plus a hash binding the approval to that exact effect. An
  approval presented for a different effect (edited recipient,
  amount, destination) does not verify — fail closed.
* Has this effect already been claimed? Claim-before-effect so a
  retry/replay of the same intent cannot apply it twice, and the
  same key with a different effect is a conflict, never a pass.
* May a paired device do this? A paired phone is not the owner
  session: it must not mint credentials or widen its own scope.

Pure stdlib, no backend imports, so every surface (agent loop,
chat gate, workflow routes, auth) can consult it without cycles.
This is the SB-01 slice of SAFE-0 Batch 1, not the whole batch:
remaining items are listed in docs/planning/CURRENT_STATE.md.
"""
from __future__ import annotations

import hashlib
import json
import re
import threading
from dataclasses import dataclass
from typing import Any

# ---------------------------------------------------------------------------
# Effect classification — the never-Always floor.
# ---------------------------------------------------------------------------

DELETE = "delete"
PUBLISH = "publish"
SPEND = "spend"
SEND = "send"

NEVER_ALWAYS_KINDS = frozenset({DELETE, PUBLISH, SPEND, SEND})

# Built-in tools whose effect is on the floor whatever the args say.
_FLOOR_TOOLS: dict[str, str] = {
    # Delete (incl. undo, which deletes/restores saved work).
    "delete_note": DELETE,
    "delete_artifact": DELETE,
    "delete_automation": DELETE,
    "delete_life_entry": DELETE,
    "delete_workflow": DELETE,
    "calendar_delete_event": DELETE,
    "undo_action": DELETE,
    # Publish.
    "publish_artifact": PUBLISH,
    # Spend: model/media budget or delegating work that spends it.
    "generate_image": SPEND,
    "render_motion_scene": SPEND,
    "delegate_to_agent": SPEND,
    "queue_for_night": SPEND,
    "run_automation_now": SPEND,
    "run_workflow": SPEND,
    "test_workflow_node": SPEND,
    # Send / arming a sender: creating or editing an automation or
    # workflow can plant send/spend steps the owner then arms.
    "create_automation": SEND,
    "create_workflow": SEND,
    "update_automation": SEND,
    "update_workflow": SEND,
}

# Arming tools: on the floor only when they switch something ON.
# Switching off is always safe; an unreadable arg fails closed.
_ARMING_TOOLS = frozenset({"set_automation_enabled",
                           "set_workflow_enabled"})

# Dynamic (MCP/connector/OpenAPI) tool names: judge the effect the
# name declares. A name that says delete/publish/send/pay is on
# the floor even though no matrix row exists for it.
_DYNAMIC_FLOOR = (
    (DELETE, re.compile(r"(^|_)delete(_|$)|(^|_)remove(_|$)|"
                        r"(^|_)destroy(_|$)|(^|_)purge(_|$)")),
    (PUBLISH, re.compile(r"(^|_)publish(_|$)|(^|_)post_public")),
    (SEND, re.compile(r"(^|_)send(_|$)|(^|_)email(_|$)|"
                      r"(^|_)notify(_|$)|(^|_)message(_|$)")),
    (SPEND, re.compile(r"(^|_)(pay|charge|purchase|spend|buy)(_|$)")),
)

# Shell commands whose effect is a delete/publish even though the
# tool name (run_bash) is generic. The destructive-target blacklist
# in permission_policy still denies the worst spellings outright;
# this floor makes ordinary deletes ask under automatic/allow_always.
_BASH_DELETE = re.compile(
    r"(?<![\w-])(rm|rmdir|del|erase|shred|truncate|unlink|"
    r"Remove-Item|Clear-Content)\b", re.IGNORECASE)
_BASH_PUBLISH = re.compile(r"\bgit\s+push\b")


def classify_tool_effect(tool_name: Any,
                         args: Any = None) -> str | None:
    """Floor kind for one tool call, or None when not on the floor.

    Fail closed on junk: a non-text tool name or non-dict args for
    an arming tool still classify (the caller then asks).
    """
    if not isinstance(tool_name, str) or not tool_name:
        return SEND  # unknown effect: ask, never blanket-allow
    if tool_name in _ARMING_TOOLS:
        if not isinstance(args, dict):
            return SEND
        enabled = args.get("enabled")
        if enabled is True:
            return SEND
        if enabled is False:
            return None
        return SEND  # unreadable arming arg: fail closed
    kind = _FLOOR_TOOLS.get(tool_name)
    if kind is not None:
        return kind
    if tool_name in ("email_create_draft", "email_list_messages",
                     "email_read_message"):
        return None  # draft/read only — there is no send tool
    if tool_name == "run_bash" and isinstance(args, dict):
        command = args.get("command")
        if isinstance(command, str):
            if _BASH_DELETE.search(command):
                return DELETE
            if _BASH_PUBLISH.search(command):
                return PUBLISH
        return None
    lowered = tool_name.lower()
    for kind, pattern in _DYNAMIC_FLOOR:
        if pattern.search(lowered):
            return kind
    return None


def is_never_always(tool_name: Any, args: Any = None) -> bool:
    """True when blanket policies must not cover this call."""
    return classify_tool_effect(tool_name, args) in NEVER_ALWAYS_KINDS


# ---------------------------------------------------------------------------
# Server-computed effect summary + approval binding.
# ---------------------------------------------------------------------------

_SECRET_SEGMENTS = frozenset({
    "password", "passwd", "secret", "token", "authorization",
    "credential", "credentials", "auth", "cookie", "session",
    "bearer", "otp", "pin", "private", "signing", "encryption",
    "api_key", "apikey", "webhook", "dsn",
})


def _redact(value: Any, depth: int = 0) -> Any:
    if depth > 6:
        return "<deep>"
    if isinstance(value, dict):
        out = {}
        for key, item in list(value.items())[:50]:
            name = str(key)
            segments = set(re.split(r"[^a-z0-9]+", name.lower()))
            if segments & _SECRET_SEGMENTS or \
                    name.lower().replace("_", "") in _SECRET_SEGMENTS:
                out[name] = "<redacted>"
            else:
                out[name] = _redact(item, depth + 1)
        return out
    if isinstance(value, (list, tuple)):
        return [_redact(item, depth + 1) for item in list(value)[:50]]
    if isinstance(value, str):
        return value if len(value) <= 300 else value[:300] + "…"
    if isinstance(value, (int, float, bool)) or value is None:
        return value
    return str(value)[:300]


@dataclass(frozen=True)
class EffectSummary:
    """What the owner is actually approving, computed server-side."""

    kind: str | None
    tool: str
    summary: str
    binding_hash: str


def effect_summary(tool_name: Any, args: Any = None) -> EffectSummary:
    """Redacted human summary + hash binding approval to this effect.

    The hash covers the full (untruncated) canonical args, so an
    approval for one recipient/amount/destination cannot be
    replayed for another; the summary truncates/redacts for display.
    Junk args hash as their repr — they never collide with a real
    approval and verification fails closed.
    """
    tool = tool_name if isinstance(tool_name, str) else "<unknown>"
    kind = classify_tool_effect(tool_name, args)
    try:
        canonical = json.dumps(
            {"tool": tool, "kind": kind, "args": args},
            sort_keys=True, default=str)
    except (ValueError, TypeError, RecursionError):
        canonical = repr((tool, kind, args))
    binding = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    shown = json.dumps(_redact(args if isinstance(args, dict) else {}),
                       sort_keys=True, default=str)
    label = kind or "action"
    return EffectSummary(
        kind=kind, tool=tool, binding_hash=binding,
        summary=f"{label}: {tool} {shown}"[:600])


def verify_approval_binding(binding_hash: Any, tool_name: Any,
                            args: Any = None) -> bool:
    """True only when the presented approval was for this exact effect."""
    if not isinstance(binding_hash, str) or len(binding_hash) != 64:
        return False
    expected = effect_summary(tool_name, args).binding_hash
    return hashlib.sha256(binding_hash.encode()).digest() == \
        hashlib.sha256(expected.encode()).digest() and \
        binding_hash == expected


# ---------------------------------------------------------------------------
# Claim-before-effect idempotency.
# ---------------------------------------------------------------------------

class EffectClaimStore:
    """Thread-safe claim-before-effect registry.

    ``claim(key, binding_hash)`` returns:
    * ``"claimed"``   — first sight; caller may apply the effect.
    * ``"duplicate"`` — same key, same effect: already claimed/done;
      caller must not apply it again.
    * ``"conflict"``  — same key, different effect: fail closed.
    ``release`` frees a claim whose effect never landed (so an
    honest retry can claim); ``complete`` keeps it claimed forever.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._claims: dict[str, tuple[str, bool]] = {}

    def claim(self, key: Any, binding_hash: Any) -> str:
        if not isinstance(key, str) or not key or \
                not isinstance(binding_hash, str) or not binding_hash:
            return "conflict"
        with self._lock:
            existing = self._claims.get(key)
            if existing is None:
                self._claims[key] = (binding_hash, False)
                return "claimed"
            return "duplicate" if existing[0] == binding_hash \
                else "conflict"

    def complete(self, key: str) -> None:
        with self._lock:
            if key in self._claims:
                self._claims[key] = (self._claims[key][0], True)

    def release(self, key: str) -> None:
        with self._lock:
            existing = self._claims.get(key)
            if existing is not None and not existing[1]:
                del self._claims[key]


# Process-wide store for surfaces without a durable claim table.
EFFECT_CLAIMS = EffectClaimStore()


# ---------------------------------------------------------------------------
# Workflow send effects (enable-arming / version-restore law).
# ---------------------------------------------------------------------------

def workflow_send_effects(definition: Any) -> list[dict]:
    """Send-class steps in a workflow definition, server-described.

    Email in send mode, external notify, mutating or secret-bearing
    HTTP, and sub-workflow steps (whose effects are not visible in
    this definition) are send effects. Draft email and inbox notify
    are not. Junk definitions fail closed: one opaque effect.
    """
    if not isinstance(definition, dict) or \
            not isinstance(definition.get("nodes"), list):
        return [{"node": "<unreadable>", "kind": SEND,
                 "detail": "workflow definition could not be read"}]
    effects: list[dict] = []
    for node in definition["nodes"]:
        if not isinstance(node, dict):
            effects.append({"node": "<unreadable>", "kind": SEND,
                            "detail": "step could not be read"})
            continue
        ntype = node.get("type")
        config = node.get("config") if isinstance(
            node.get("config"), dict) else {}
        node_id = str(node.get("id") or ntype or "<step>")
        if ntype == "email" and config.get("mode") == "send":
            dest = str(config.get('to', '?'))
            effects.append({
                "node": node_id, "kind": SEND,
                "detail": f"send email to {dest}" + (
                    " (address filled in from run input at run time)"
                    if "{{" in dest else "")})
        elif ntype == "notify" and \
                config.get("channel", "inbox") != "inbox":
            dest = str(config.get('url', '?'))
            effects.append({
                "node": node_id, "kind": SEND,
                "detail": f"notify via {config.get('channel')} "
                          f"to {dest}" + (
                    " (address filled in from run input at run time)"
                    if "{{" in dest else "")})
        elif ntype == "http_request" and (
                str(config.get("method", "GET")).upper() != "GET"
                or config.get("integration_id")
                or config.get("secret_ref")):
            dest = str(config.get('url', '?'))
            effects.append({
                "node": node_id, "kind": SEND,
                "detail": f"{str(config.get('method', 'GET')).upper()} "
                          f"{dest}" + (
                    " (address filled in from run input at run time)"
                    if "{{" in dest else "")})
        elif ntype == "workflow":
            effects.append({
                "node": node_id, "kind": SEND,
                "detail": "run another workflow (its steps are "
                          "not visible here)"})
    return effects


def workflow_effect_binding(definition: Any) -> EffectSummary:
    """Summary+hash the owner acknowledges when arming a workflow.

    SB-02: the hash binds the send effects and the graph shape
    (nodes minus canvas x/y, edges, subgraphs) — not runtime
    bookkeeping such as ``settings._trigger_state``, which the
    event-trigger poller rewrites in the stored definition and
    would otherwise silently invalidate a valid acknowledgement.
    Editing a recipient/destination/method still changes the hash.
    """
    effects = workflow_send_effects(definition)
    shape: Any = definition
    if isinstance(definition, dict):
        nodes = definition.get("nodes")
        shape = {
            "nodes": [
                {k: v for k, v in node.items() if k not in ("x", "y")}
                if isinstance(node, dict) else node
                for node in nodes] if isinstance(nodes, list) else nodes,
            "edges": definition.get("edges"),
            "subgraphs": definition.get("subgraphs"),
        }
    canonical = json.dumps(
        {"effects": effects, "definition": shape},
        sort_keys=True, default=str)
    binding = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    if effects:
        summary = "; ".join(
            f"step {e['node']}: {e['detail']}" for e in effects)
    else:
        summary = "no send steps"
    return EffectSummary(kind=SEND if effects else None,
                         tool="workflow", summary=summary[:600],
                         binding_hash=binding)


# ---------------------------------------------------------------------------
# Paired-device scope.
# ---------------------------------------------------------------------------

# Mutations a paired device must never perform: minting/revoking
# credentials, account security, device administration, and
# planting blanket approvals. Reads stay allowed; ordinary use
# (chat, runs, approvals decided once) stays allowed.
_PAIRED_DENIED_MUTATIONS = (
    re.compile(r"^/api/security(/|$)"),
    re.compile(r"^/api/devices(/|$)"),
    re.compile(r"^/api/auth/(change-password|forgot-password|"
               r"reset-password|register)(/|$)"),
    re.compile(r"^/api/permissions/tools(/|$)"),
    re.compile(r"^/api/approvals/[^/]+/always$"),
    # SB-07 untrusted definitions: a paired phone must not import,
    # install or enable external tool definitions (skills, MCP
    # servers, OpenAPI tool servers), bind MCP tools to an artifact
    # (the binding is the consent record), or expose an agent as an
    # MCP server. Those are owner-session decisions; the route-level
    # session gate (preview_tokens.require_session) is the second
    # lock on the same doors.
    re.compile(r"^/api/skills/(install|import)(/|$)"),
    re.compile(r"^/api/skills/[^/]+/update$"),
    re.compile(r"^/api/mcp-servers(/|$)"),
    re.compile(r"^/api/tools/openapi(/|$)"),
    re.compile(r"^/api/artifacts/[^/]+/mcp/bindings$"),
)


def paired_device_allows(method: Any, path: Any) -> bool:
    """False when a paired-device token must be refused this request."""
    if not isinstance(method, str) or not isinstance(path, str):
        return False
    if method.upper() in ("GET", "HEAD", "OPTIONS"):
        return True
    return not any(p.search(path) for p in _PAIRED_DENIED_MUTATIONS)


def workflow_send_authorized(definition: Any, ack: Any) -> bool:
    """SB-02 execution-time law: send steps may fire only under an
    acknowledgement bound to the exact current send effects.

    No send effects -> nothing to authorize. Missing/wrong/stale
    ack (definition edited since arming, legacy armed row with no
    stored ack, agent-armed without the owner's effect ack) fails
    closed. ``definition`` must already be subgraph-expanded by the
    caller so nested send steps are visible."""
    if not workflow_send_effects(definition):
        return True
    if not isinstance(ack, str) or len(ack) != 64:
        return False
    return ack == workflow_effect_binding(definition).binding_hash


def workflow_send_refusal(definition: Any) -> str:
    """Plain-language refusal naming the exact send effects."""
    binding = workflow_effect_binding(definition)
    return (
        "This workflow can send things by itself: "
        f"{binding.summary}. It has no owner approval for exactly "
        "those steps, so nothing was sent. Open the workflow, "
        "switch it on, and confirm those exact steps first "
        f"(effect_ack_hash: {binding.binding_hash}).")
