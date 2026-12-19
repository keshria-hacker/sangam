"""
hook_monitor.py — External-agent hook monitor + persistent approval
queue (the approvals tray pattern, no brand assets, no notch clone).

An external agent (Claude Code, Codex, Gemini, ...) runs a small relay
as a hook command. The relay is THIS module's ``relay_event``: it
takes one stdin-JSON event, normalizes it onto canonical event names,
and appends approval requests to Sangam's FIFO approval queue.

Hard rules, copied from the reference behaviour:

- NEVER BLOCK the agent. Fire-and-forget events return at once; only
  a ``PermissionRequest`` waits, and only up to the caller's budget
  (the queue's ``wait_for_decision`` timeout, default 110 s, matching
  the reference decision budget). Connect/queue failures never raise
  into the agent: ``relay_stdin_line`` returns an exit-0 "no opinion"
  reply and the session carries on untouched.
- FIFO queue, ``max_pending = 5``: beyond that, the newest request
  falls back to its terminal (status ``fallback``) instead of queuing
  — the agent re-asks in its own terminal.
- STALE-CLICK GUARD: a decision applies ONLY if the clicked card is
  still the queue head. Deciding a non-head request returns
  ``{"ok": False, "error": "stale"}`` and changes nothing — a stale
  click can never answer the wrong request.
- Field caps: ordinary fields capped at 2,000 chars; Edit/Write diff
  fields at 256 KB each (512 KB total), because the live diff needs
  them. Oversize non-diff fields are truncated; they never poison
  the queue.
- Persistence: when a ``store_path`` is given, the queue is written
  atomically (tmp + rename) on every mutation and reloaded on init,
  so a restart does not drop in-flight approvals. Every mutation is
  a locked read-modify-write (``json_store.atomic_update``: per-path
  thread lock + file lock, re-read fresh, tmp + fsync + rename), so
  concurrent writers — the HTTP routes build a fresh store per
  request, and the hook-monitor CLI is a second process — cannot lose
  each other's approvals (D-OPT9-3). Stored requests carry no
  secrets: only the tool, a capped command/input preview,
  session/project labels — never credentials. The raw token/phone
  path is separate (see ``phone_approval.py``).
- Event normalization: every agent's event names map onto the
  canonical set (Gemini ``BeforeTool`` -> ``PreToolUse``, etc.).

The SQLAlchemy row below follows the lan_pairing pattern (new tables
in new module files, never models.py); routes hydrate the in-memory
queue from these rows when they need DB durability instead of the
JSON store. The queue logic itself never touches the DB, so tests
drive it directly.
"""
from __future__ import annotations

import json
import time
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


from .json_store import atomic_update, read_json_locked

# P40-PERF: tables live in the light hook_models module (startup
# registration must not compile this module); re-exported
# identical so existing importers are unchanged.
from .hook_models import (  # noqa: F401,E402
    HookApprovalRow,
)

MAX_PENDING = 5
FIELD_CAP = 2000
DIFF_FIELD_CAP = 256 * 1024
DIFF_TOTAL_CAP = 512 * 1024
DECISION_BUDGET_S = 110.0

# Canonical event names. Other agents' names map onto these.
CANONICAL_EVENTS = {"SessionStart", "UserPromptSubmit", "PreToolUse",
                    "PostToolUse", "Stop", "SessionEnd", "SubagentStart",
                    "SubagentStop", "PermissionRequest"}
EVENT_ALIASES = {
    "BeforeTool": "PreToolUse",
    "AfterTool": "PostToolUse",
    "PreTool": "PreToolUse",
    "PostTool": "PostToolUse",
    "ToolUse": "PreToolUse",
    "Permission": "PermissionRequest",
    "ApprovalRequest": "PermissionRequest",
}

DIFF_FIELDS = {"old_text", "new_text", "diff", "file_diff", "content"}


def _now() -> datetime:
    return datetime.now(UTC)


def normalize_event_name(name: str) -> str:
    """Map an agent's event name onto the canonical set; unknown
    names pass through unchanged (never rejected — an unknown event
    is a no-opinion event, not an error)."""
    name = (name or "").strip()
    return EVENT_ALIASES.get(name, name)


def cap_fields(payload: dict[str, Any]) -> dict[str, Any]:
    """Cap every string field; diff fields get the large cap, others
    the small one, with the diff total capped at 512 KB."""
    out: dict[str, Any] = {}
    diff_total = 0
    if not isinstance(payload, dict):
        return out
    for key, value in payload.items():
        if not isinstance(value, str):
            # FIX25-BE: nested containers passed through uncapped —
            # a hook payload could carry a multi-MB list/dict past
            # every field cap. Only scalars ride along; containers
            # are dropped (the queue stores previews, not payloads).
            if value is None or isinstance(value, (bool, int, float)):
                out[key] = value
            continue
        if key in DIFF_FIELDS:
            allowed = min(DIFF_FIELD_CAP, max(0, DIFF_TOTAL_CAP - diff_total))
            out[key] = value[:allowed]
            diff_total += len(out[key])
        else:
            out[key] = value[:FIELD_CAP]
    return out


@dataclass
class QueuedApproval:
    id: str
    session_id: str
    agent: str
    tool: str
    command_preview: str
    status: str = "pending"  # pending | decided | fallback | expired
    decision: str = ""       # allow | deny (only when decided)
    created_at: float = field(default_factory=time.time)

    def to_dict(self) -> dict[str, Any]:
        return {"id": self.id, "session_id": self.session_id, "agent": self.agent,
                "tool": self.tool, "command_preview": self.command_preview,
                "status": self.status, "decision": self.decision,
                "created_at": self.created_at}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "QueuedApproval":
        if not isinstance(data, dict) or not data.get("id"):
            raise ValueError("queued approval without an id")
        status = data.get("status", "pending")
        if status not in ("pending", "decided", "fallback", "expired"):
            status = "pending"
        decision = data.get("decision", "")
        created_at = float(data.get("created_at", time.time()))
        if created_at != created_at or created_at in (
                float("inf"), float("-inf")):
            raise ValueError("queued approval with non-finite created_at")
        return cls(id=str(data["id"])[:128],
                   session_id=str(data.get("session_id") or "")[:128],
                   agent=str(data.get("agent") or "")[:64],
                   tool=str(data.get("tool") or "")[:128],
                   command_preview=str(
                       data.get("command_preview") or "")[:FIELD_CAP],
                   status=status,
                   decision=decision if decision in ("allow", "deny") else "",
                   created_at=created_at)


#: FIX25-BE: decided/fallback history kept for recent lookups. The
#: queue previously appended forever — the store file grew without
#: bound and every locked mutation rewrote/ rescanned all of it
#: (O(n) per enqueue, O(n^2) over a long-lived install).
MAX_HISTORY = 1000


def _prune(items: list[QueuedApproval]) -> list[QueuedApproval]:
    """All pending (FIFO order intact) + newest MAX_HISTORY others."""
    history = [q for q in items if q.status != "pending"]
    if len(history) <= MAX_HISTORY:
        return items
    drop = {id(q) for q in history[:len(history) - MAX_HISTORY]}
    return [q for q in items if id(q) not in drop]


def _expire_stale(items: list[QueuedApproval],
                  now: float | None = None) -> int:
    """FIX26-SEC: a pending request older than the decision budget
    can no longer reach its agent (it fell back to its terminal),
    yet it stayed decidable forever and five stale heads blocked
    every new request into fallback. Expire it in place; the
    caller persists on mutation, reads filter through this too."""
    moment = time.time() if now is None else now
    expired = 0
    for item in items:
        if item.status == "pending" \
                and moment - item.created_at > DECISION_BUDGET_S:
            item.status = "expired"
            expired += 1
    return expired


def _items_from_raw(raw: Any) -> list[QueuedApproval]:
    """Parse a stored queue list; corrupt content starts empty (D-OPT9-3).

    The pre-fix ``__init__`` emptied the whole queue on ANY bad entry;
    that behaviour is preserved — a store file is all-or-nothing, and
    a half-parsed queue would silently drop approvals either way.
    FIX25-BE: a corrupt ``created_at`` (``"soon"``, ``1e999``) raised
    ValueError/OverflowError past every guard and crashed queue
    construction/reload instead of starting empty.
    """
    if not isinstance(raw, list):
        return []
    try:
        return _prune([QueuedApproval.from_dict(item) for item in raw])
    except (KeyError, TypeError, AttributeError, ValueError, OverflowError):
        return []


class ApprovalQueue:
    """FIFO queue with max-pending fallback + stale-click guard.

    ``head()`` is the request on the card. ``decide()`` refuses any
    request that is not the head. Overflow requests are NOT queued:
    they return with status ``fallback`` so the agent re-asks in its
    own terminal.
    """

    def __init__(self, store_path: str | Path | None = None):
        self.store_path = Path(store_path) if store_path else None
        self._queue: list[QueuedApproval] = []
        if self.store_path and self.store_path.exists():
            try:
                raw = json.loads(self.store_path.read_text(encoding="utf-8"))
                self._queue = _items_from_raw(raw)
            except (json.JSONDecodeError, OSError, KeyError, TypeError,
                    ValueError, RecursionError):
                self._queue = []

    def _reload(self) -> None:
        """Refresh in-memory state from disk (D-OPT9-3).

        A long-lived queue (the hook-monitor CLI relays many lines
        through one instance) must never serve a stale head after
        another writer — the server — decided an approval. Reads are
        taken under the path lock so they order against an in-process
        writer; the atomic rename already protects against torn
        reads. Memory-only queues (no store path) have nothing to
        refresh.
        """
        if not self.store_path:
            return
        self._queue = _items_from_raw(read_json_locked(self.store_path, []))

    def pending(self) -> list[QueuedApproval]:
        self._reload()
        _expire_stale(self._queue)
        return [q for q in self._queue if q.status == "pending"]

    def head(self) -> QueuedApproval | None:
        pending = self.pending()
        return pending[0] if pending else None

    @staticmethod
    def _enqueue_into(items: list[QueuedApproval], session_id: str, agent: str,
                      tool: str, command_preview: str) -> QueuedApproval:
        """Pure enqueue against an explicit list (D-OPT9-3).

        The list is the freshly-read store state when file-backed, or
        ``self._queue`` when memory-only — one code path for both, so
        the overflow rule and the cap cannot drift between them.
        """
        _expire_stale(items)
        if len([q for q in items if q.status == "pending"]) >= MAX_PENDING:
            overflow = QueuedApproval(
                id=f"hq-{uuid.uuid4().hex[:12]}", session_id=session_id, agent=agent,
                tool=tool, command_preview=(command_preview or "")[:FIELD_CAP],
                status="fallback")
            items.append(overflow)
            items[:] = _prune(items)
            return overflow
        item = QueuedApproval(
            id=f"hq-{uuid.uuid4().hex[:12]}", session_id=session_id, agent=agent,
            tool=tool, command_preview=(command_preview or "")[:FIELD_CAP])
        items.append(item)
        items[:] = _prune(items)
        return item

    @staticmethod
    def _decide_into(items: list[QueuedApproval], approval_id: str,
                     decision: str) -> dict[str, Any]:
        """Pure decide against an explicit list (D-OPT9-3). Decides
        the HEAD request only; stale clicks are refused and change
        nothing. ``decision`` is validated by the caller before this
        runs, so a bad decision never reaches the store file."""
        _expire_stale(items)
        pending = [q for q in items if q.status == "pending"]
        head = pending[0] if pending else None
        if head is None:
            return {"ok": False, "error": "queue empty"}
        if head.id != approval_id:
            return {"ok": False, "error": "stale",
                    "detail": "The clicked card is no longer the queue head; "
                              "the decision was not applied."}
        head.status = "decided"
        head.decision = decision
        # Newest history last, so pruning never drops the decision
        # a waiting agent is about to poll for.
        items.remove(head)
        items.append(head)
        items[:] = _prune(items)
        return {"ok": True, "id": head.id, "decision": decision}

    def enqueue(self, session_id: str, agent: str, tool: str,
                command_preview: str) -> QueuedApproval:
        if not self.store_path:
            return self._enqueue_into(self._queue, session_id, agent, tool,
                                      command_preview)
        # D-OPT9-3: read-modify-write inside the store lock — a fresh
        # store per HTTP request (deep_routes._queue) plus the CLI
        # process used to load once, mutate a private copy, and
        # persist last-writer-wins, silently dropping the other's
        # approval. The mutation runs against the freshly-read file
        # and the result is the item from THAT state.
        def _mutate(raw: Any) -> tuple[list[dict[str, Any]], QueuedApproval]:
            items = _items_from_raw(raw)
            item = self._enqueue_into(items, session_id, agent, tool,
                                      command_preview)
            return [q.to_dict() for q in items], item

        new_raw, item = atomic_update(self.store_path, _mutate, default=[])
        self._queue = _items_from_raw(new_raw)
        return item

    def decide(self, approval_id: str, decision: str) -> dict[str, Any]:
        """Decide the HEAD request only. Stale clicks are refused and
        change nothing. ``decision`` must be 'allow' or 'deny'."""
        if decision not in ("allow", "deny"):
            return {"ok": False, "error": "decision must be 'allow' or 'deny'"}
        if not self.store_path:
            return self._decide_into(self._queue, approval_id, decision)
        # D-OPT9-3: same locked read-modify-write as enqueue — two
        # concurrent decides on one head now serialise: the first
        # wins, the second re-reads a decided head and gets "stale"
        # (or "queue empty") instead of both persisting over each other.
        def _mutate(raw: Any) -> tuple[list[dict[str, Any]], dict[str, Any]]:
            items = _items_from_raw(raw)
            result = self._decide_into(items, approval_id, decision)
            return [q.to_dict() for q in items], result

        new_raw, result = atomic_update(self.store_path, _mutate, default=[])
        self._queue = _items_from_raw(new_raw)
        return result

    def get(self, approval_id: str) -> QueuedApproval | None:
        self._reload()
        _expire_stale(self._queue)
        for item in self._queue:
            if item.id == approval_id:
                return item
        return None


def relay_event(event: dict[str, Any], queue: ApprovalQueue | None) -> dict[str, Any]:
    """Relay one hook event. Never raises, never blocks: when the
    queue is unavailable (Sangam down) the reply is exit-0
    'no-opinion' and the agent carries on untouched. Only
    PermissionRequest events create queue entries; everything else is
    acknowledged and dropped (the queue is an approval surface, not a
    telemetry sink)."""
    try:
        if queue is None:
            return {"decision": "no-opinion", "reason": "sangam unavailable"}
        raw_event = (event or {}).get("event") or (event or {}).get("hook_event_name") or ""
        name = normalize_event_name(str(raw_event))
        if name != "PermissionRequest":
            return {"decision": "no-opinion", "event": name}
        payload = cap_fields((event or {}).get("payload") or (event or {}).get("input") or {})
        tool = str(payload.get("tool") or payload.get("tool_name") or "")
        command = str(payload.get("command") or payload.get("input") or payload.get("command_preview") or "")
        agent = str((event or {}).get("monitor_agent") or (event or {}).get("agent") or "")
        # Agent tags are validated like the reference contract: lowercase
        # alnum-dash, 1..24 chars; anything else is dropped to "".
        import re as _re
        if agent and not _re.fullmatch(r"[a-z0-9-]{1,24}", agent):
            agent = ""
        item = queue.enqueue(session_id=str((event or {}).get("session_id") or ""),
                             agent=agent, tool=tool, command_preview=command[:FIELD_CAP])
        if item.status == "fallback":
            return {"decision": "no-opinion", "reason": "queue full; re-ask in terminal",
                    "approval_id": item.id}
        return {"decision": "pending", "approval_id": item.id,
                "detail": "Queued for approval; the agent waits up to the decision budget."}
    except Exception:
        # Never block the agent on a relay failure.
        return {"decision": "no-opinion", "reason": "relay error"}


def relay_stdin_line(line: str, queue: ApprovalQueue | None) -> dict[str, Any]:
    """Parse one stdin JSON line and relay it. Unparseable input is
    still exit-0 no-opinion — a malformed hook line must never kill
    the agent that invoked it."""
    try:
        event = json.loads(line)
        if not isinstance(event, dict):
            return {"decision": "no-opinion", "reason": "not a JSON object"}
        return relay_event(event, queue)
    except (json.JSONDecodeError, TypeError, ValueError, RecursionError):
        return {"decision": "no-opinion", "reason": "unparseable hook payload"}


def default_queue_path() -> str:
    """Shared default queue file (D-STAB14-9): the server data dir
    (``BASE_DIR/history``, next to ``sangam.db``), so the hook-monitor CLI
    and the HTTP routes share one file with no operator config. Both sides
    must call THIS helper — a second copy of the path computation drifted
    once already (``api_routes`` is one level deeper than ``backend/``)."""
    return str(Path(__file__).resolve().parent.parent / "history" / "hook_queue.json")


if __name__ == "__main__":
    # Hook-command entry point: read stdin JSON lines, relay each to
    # the approval queue, print one JSON reply per line, exit 0 always.
    # The queue store path comes from SANGAM_HOOK_QUEUE_PATH (unset =
    # the shared default below, the same file the HTTP routes read —
    # D-STAB14-9: memory-only by default meant the server could never
    # see the CLI's approvals, so the phone round-trip could not work
    # end to end without operator config). Never exits non-zero: a
    # hook failure must never kill the agent that invoked it.
    import os as _os
    import sys as _sys

    _store = _os.environ.get("SANGAM_HOOK_QUEUE_PATH") or default_queue_path()
    _queue: ApprovalQueue | None = None
    try:
        _queue = ApprovalQueue(_store)
    except Exception:
        _queue = None
    for _line in _sys.stdin:
        _line = _line.strip()
        if not _line:
            continue
        print(json.dumps(relay_stdin_line(_line, _queue)), flush=True)
    _sys.exit(0)
