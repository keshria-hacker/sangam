"""agent_runtime/approval.py — async approval channel (Batch 10).

the async approvals's portable lesson (out-of-context notification routing) +
the approvals tray's ambient approval UX, on top of Sangam's existing approval
backend — NOT a replacement for it:

* The per-run approval policy (default/automatic/always_ask), the
  risk-tier policy (blacklist wins), and the durable DB approval rows
  in ``hooks.py`` are unchanged. This module adds the *waiting shape*.
* Old shape (blocking): the SSE stream stalls on a gated call until
  the user answers in chat.
* New shape (async): :func:`defer` parks the risky call in the tray
  with a capped preview; the run continues with independent calls
  only (see ``loop.independent_calls``); the decision arrives later
  from chat OR from a paired LAN device through the tray endpoint.
  A deferred call is never executed before its decision, and a
  decision applies exactly once — a second decision is refused.

The tray store here is in-memory per process (the "Needs you" tray in
Work). Durable approval rows remain the audit log: callers that have
a DB session should still record the row via ``hooks.record_approval_row``
exactly as ``code_agent.run_agent`` does today; this channel does not
invent its own audit trail.
"""
from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field


@dataclass
class DeferredApproval:
    """One risky call waiting in the tray."""

    id: str
    run_id: str
    tool: str
    args_preview: str
    status: str = "pending"  # pending | approved | denied | expired
    decision: str = ""
    reason: str = ""
    source: str = ""  # "chat" | "paired-device" | "" (undecided)
    call_id: str = ""  # tool-call id, so the run matches the decision back
    owner_id: str | None = None  # P5-C: account that deferred the call
    created_at: float = field(default_factory=time.time)

    def to_dict(self) -> dict:
        return {"id": self.id, "run_id": self.run_id, "tool": self.tool,
                "args_preview": self.args_preview, "status": self.status,
                "decision": self.decision, "reason": self.reason,
                "source": self.source, "created_at": self.created_at}


_SECRET_KEY_PARTS = ("password", "passwd", "secret", "token",
                     "api_key", "apikey", "authorization",
                     "credential", "private_key")


def _redact_preview(value, key: str = ""):
    if any(part in key.lower() for part in _SECRET_KEY_PARTS):
        return "[redacted]"
    if isinstance(value, dict):
        return {k: _redact_preview(v, str(k)) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_redact_preview(v) for v in value]
    return value


class AsyncApprovalChannel:
    """Tray for deferred approvals with exactly-once decisions.

    P5-C: items are owner-stamped; the API filters tray/strip by
    owner and a wrong-owner decision reads as unknown. Bounded:
    decided items evict first, then oldest pending."""

    MAX_ITEMS = 512

    def __init__(self) -> None:
        self._items: dict[str, DeferredApproval] = {}

    def defer(self, run_id: str, tool: str, args: dict | None = None,
              call_id: str | None = None,
              owner_id: str | None = None) -> DeferredApproval:
        """Park a risky call. ``args`` are preview-capped, never stored raw
        beyond 500 chars (previews only — the full args stay with the run)."""
        # P20-AUTO-AGENT: the preview is shown in the tray (and to a
        # paired device) — secret-looking values are redacted, the
        # rest stays readable so the user can judge the call.
        preview = "" if args is None else str(_redact_preview(args))[:500]
        item = DeferredApproval(
            id=f"def-{uuid.uuid4().hex[:12]}", run_id=run_id or "",
            tool=tool, args_preview=preview, call_id=call_id or "",
            owner_id=owner_id)
        self._items[item.id] = item
        while len(self._items) > self.MAX_ITEMS:
            decided = next((i for i in self._items.values()
                            if i.status != "pending"), None)
            victim = decided or next(iter(self._items.values()))
            del self._items[victim.id]
        return item

    def pending(self, run_id: str | None = None,
                owner_id: str | None = None,
                *, filter_owner: bool = False) -> list[DeferredApproval]:
        items = [i for i in self._items.values() if i.status == "pending"]
        if run_id is not None:
            items = [i for i in items if i.run_id == run_id]
        if filter_owner:
            items = [i for i in items if i.owner_id == owner_id]
        return items

    def get(self, approval_id: str) -> DeferredApproval | None:
        return self._items.get(approval_id)

    def decide(self, approval_id: str, approved: bool,  # noqa: PLR0913 — owner scope
               source: str = "chat", reason: str = "",
               owner_id: str | None = None, 
               *, filter_owner: bool = False) -> dict:
        """Apply a decision exactly once. Returns {ok, ...} or {ok: False, error}.
        With ``filter_owner``, another account's item is unknown."""
        item = self._items.get(approval_id)
        if item is None or (filter_owner and item.owner_id != owner_id):
            return {"ok": False, "error": f"unknown deferred approval: {approval_id!r}"}
        if item.status != "pending":
            return {"ok": False, "error": f"approval already {item.status}; decisions apply once"}
        if source not in ("chat", "paired-device"):
            return {"ok": False, "error": "source must be 'chat' or 'paired-device'"}
        # P20-AUTO-AGENT: any truthy value approved — the string
        # "false" included. A decision is a real boolean or it is
        # refused and the call stays pending.
        if not isinstance(approved, bool):
            return {"ok": False,
                    "error": "approved must be true or false"}
        item.status = "approved" if approved else "denied"
        item.decision = "allow" if approved else "deny"
        item.source = source
        item.reason = (reason or "")[:500]
        return {"ok": True, "id": item.id, "status": item.status,
                "decision": item.decision, "source": source}

    def tray(self, owner_id: str | None = None,
             *, filter_owner: bool = False) -> list[dict]:
        """The 'Needs you' tray: pending items first, then decided."""
        pending = [i.to_dict() for i in self.pending(
            owner_id=owner_id, filter_owner=filter_owner)]
        decided = [i.to_dict() for i in self._items.values()
                   if i.status != "pending"
                   and (not filter_owner or i.owner_id == owner_id)]
        return pending + decided


# Process-wide tray (the Work destination polls this via the API).
CHANNEL = AsyncApprovalChannel()
