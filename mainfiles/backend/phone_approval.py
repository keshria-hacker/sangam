"""
phone_approval.py — Scoped phone-approval token (narrower alternative
to full LAN UI access).

Sangam's LAN pairing hands a phone the whole UI. Sometimes the phone
should answer exactly ONE queued approval and nothing else. This
module issues that token:

- A token is good for exactly ONE queued approval decision, matched
  to the EXACT request it was issued for: the approval id plus a
  fingerprint of the request (tool + capped command preview + session
  id). Presenting the token against a different request fails, even
  before the single-use check — a token can never be replayed onto a
  newer, scarier request.
- The server stores ONLY the SHA-256 hash of the token (same pattern
  as LAN device tokens): the raw token is returned exactly once, at
  issue time, and never again. A stolen store yields no usable token.
- Tokens expire (default 15 minutes) and are single-use: a successful
  consume marks the token used, and any second use fails.
- A token is NEVER full-account access: it carries no user session,
  no LAN device token, and no authority beyond the one decision named
  in it. It cannot list, read, or act on anything else; routes must
  check the token against the queued approval and then apply the
  decision through the normal approval path (including the queue's
  stale-click head check).

Persistence: when a ``store_path`` is given, issued tokens are
written atomically (hashes only) and reloaded on init. Every
mutation is a locked read-modify-write (``json_store.atomic_update``:
per-path thread lock + file lock, re-read fresh, tmp + fsync +
rename), so concurrent writers — the HTTP routes build a fresh store
per request — cannot lose each other's tokens (D-OPT9-3). The
SQLAlchemy row follows the lan_pairing pattern for routes that want
DB durability instead of the JSON store.
"""
from __future__ import annotations

import hashlib
import json
import secrets
import time
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import DateTime, String
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base
from .json_store import atomic_update
from .token_hash import hash_token

TOKEN_TTL_S = 900  # 15 minutes


def default_phone_store_path() -> str:
    """Shared default phone-token file (D-STAB14-9): the server data dir,
    next to the queue file. Single helper, shared with the HTTP routes —
    see hook_monitor.default_queue_path for why the path is computed once."""
    return str(Path(__file__).resolve().parent.parent / "history" / "phone_approval_tokens.json")


def _now() -> datetime:
    return datetime.now(UTC)


class PhoneApprovalTokenRow(Base):
    """Durable row for one scoped phone-approval token (hash only)."""

    __tablename__ = "phone_approval_tokens"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    approval_id: Mapped[str] = mapped_column(String(64), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    request_fingerprint: Mapped[str] = mapped_column(String(64), index=True)
    used: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    expires_at: Mapped[datetime] = mapped_column(DateTime)


def request_fingerprint(approval_id: str, tool: str, command_preview: str,
                        session_id: str = "") -> str:
    """Fingerprint binding a token to the exact request: approval id
    + tool + capped command preview + session. Any change to the
    request changes the fingerprint, so the token stops matching."""
    material = "\n".join([approval_id or "", tool or "",
                          (command_preview or "")[:2000], session_id or ""])
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


# SG-0592 (D-CQ-8): alias for the shared helper in token_hash.py.
_hash_token = hash_token


@dataclass
class PhoneApprovalToken:
    id: str
    approval_id: str
    token_hash: str
    fingerprint: str
    used: bool = False
    created_at: float = field(default_factory=time.time)
    expires_at: float = field(default_factory=lambda: time.time() + TOKEN_TTL_S)

    @property
    def expired(self) -> bool:
        return time.time() >= self.expires_at

    def to_dict(self) -> dict[str, Any]:
        return {"id": self.id, "approval_id": self.approval_id,
                "token_hash": self.token_hash, "fingerprint": self.fingerprint,
                "used": self.used, "created_at": self.created_at,
                "expires_at": self.expires_at}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "PhoneApprovalToken":
        return cls(id=str(data["id"]), approval_id=data["approval_id"],
                   token_hash=data["token_hash"], fingerprint=data["fingerprint"],
                   used=bool(data.get("used", False)),
                   created_at=float(data.get("created_at", time.time())),
                   expires_at=float(data.get("expires_at", time.time() + TOKEN_TTL_S)))


def _tokens_from_raw(raw: Any) -> list[PhoneApprovalToken]:
    """Parse a stored token list; corrupt content starts empty
    (D-OPT9-3) — the pre-fix ``__init__`` behaviour, preserved."""
    try:
        return [PhoneApprovalToken.from_dict(item) for item in (raw or [])]
    except (KeyError, TypeError, AttributeError):
        return []


class PhoneApprovalStore:
    """Issue + consume scoped tokens. Raw tokens exist only in the
    return value of ``issue``; the store holds hashes."""

    def __init__(self, store_path: str | Path | None = None):
        self.store_path = Path(store_path) if store_path else None
        self._tokens: list[PhoneApprovalToken] = []
        if self.store_path and self.store_path.exists():
            try:
                raw = json.loads(self.store_path.read_text(encoding="utf-8"))
                self._tokens = _tokens_from_raw(raw)
            except (json.JSONDecodeError, OSError, KeyError, TypeError):
                self._tokens = []

    @staticmethod
    def _issue_into(tokens: list[PhoneApprovalToken], approval_id: str, tool: str,
                    command_preview: str, session_id: str = "") -> tuple[dict[str, Any], PhoneApprovalToken]:
        """Pure issue against an explicit list (D-OPT9-3). Returns the
        public issue dict (raw token exactly once) and the stored
        record (hash only)."""
        raw = secrets.token_urlsafe(32)
        token = PhoneApprovalToken(
            id=f"pa-{uuid.uuid4().hex[:12]}", approval_id=approval_id,
            token_hash=_hash_token(raw),
            fingerprint=request_fingerprint(approval_id, tool, command_preview, session_id))
        tokens.append(token)
        return ({"token": raw, "token_id": token.id, "approval_id": approval_id,
                 "expires_at": token.expires_at,
                 "scope": "one approval decision only — not account access"}, token)

    @staticmethod
    def _consume_into(tokens: list[PhoneApprovalToken], raw_token: str,
                      approval_id: str, expected_fingerprint: str,
                      decision: str) -> dict[str, Any]:
        """Pure consume against an explicit list (D-OPT9-3). Fails
        (without consuming) on: unknown token, expired token,
        already-used token, approval mismatch, or request-fingerprint
        mismatch. Succeeds exactly once. ``decision`` is validated by
        the caller before this runs. The expected fingerprint is
        computed by the caller (it needs the full request); this
        helper only compares it, keeping its argument list at five."""
        token_hash = _hash_token(raw_token or "")
        token = next((t for t in tokens if t.token_hash == token_hash), None)
        if token is None:
            return {"ok": False, "error": "unknown token"}
        if token.used:
            return {"ok": False, "error": "token already used"}
        if token.expired:
            return {"ok": False, "error": "token expired"}
        if token.approval_id != approval_id:
            return {"ok": False, "error": "token is for a different approval"}
        if token.fingerprint != expected_fingerprint:
            return {"ok": False, "error": "request changed since the token was issued"}
        token.used = True
        return {"ok": True, "approval_id": approval_id, "decision": decision,
                "token_id": token.id}

    def issue(self, approval_id: str, tool: str, command_preview: str,
              session_id: str = "") -> dict[str, Any]:
        """Issue a token for one approval. Returns the raw token
        exactly once (plus its id/expiry for the caller to display);
        the store keeps only the hash."""
        if not self.store_path:
            issued, _ = self._issue_into(self._tokens, approval_id, tool,
                                         command_preview, session_id)
            return issued
        # D-OPT9-3: locked read-modify-write — two concurrent issues
        # used to load the same list and persist last-writer-wins,
        # silently dropping the other's token.
        def _mutate(raw: Any) -> tuple[list[dict[str, Any]], dict[str, Any]]:
            tokens = _tokens_from_raw(raw)
            issued, _ = self._issue_into(tokens, approval_id, tool,
                                         command_preview, session_id)
            return [t.to_dict() for t in tokens], issued

        new_raw, issued = atomic_update(self.store_path, _mutate, default=[])
        self._tokens = _tokens_from_raw(new_raw)
        return issued

    def consume(self, raw_token: str, approval_id: str, tool: str,
                command_preview: str, decision: str,
                session_id: str = "") -> dict[str, Any]:
        """Consume a token for one decision. Fails (without consuming)
        on: unknown token, expired token, already-used token, approval
        mismatch, or request-fingerprint mismatch. Succeeds exactly
        once, returning the decision for the caller to apply through
        the normal approval path."""
        if decision not in ("allow", "deny"):
            return {"ok": False, "error": "decision must be 'allow' or 'deny'"}
        expected = request_fingerprint(approval_id, tool, command_preview, session_id)
        if not self.store_path:
            return self._consume_into(self._tokens, raw_token, approval_id,
                                      expected, decision)
        # D-OPT9-3: locked read-modify-write — the consume decision is
        # computed from the freshly-read file, so two concurrent
        # consumes of one token serialise: the first marks it used,
        # the second re-reads a used token and fails instead of both
        # succeeding on their own stale copies. The file is the
        # source of truth: in-memory state is refreshed from the
        # persisted result, never trusted over it.
        def _mutate(raw: Any) -> tuple[list[dict[str, Any]], dict[str, Any]]:
            tokens = _tokens_from_raw(raw)
            result = self._consume_into(tokens, raw_token, approval_id,
                                        expected, decision)
            return [t.to_dict() for t in tokens], result

        new_raw, result = atomic_update(self.store_path, _mutate, default=[])
        self._tokens = _tokens_from_raw(new_raw)
        return result

    def release(self, raw_token: str) -> bool:
        """Undo a consume this caller just made (OPT-5, D-OPT5-3).

        The ``phone_consume`` route consumes first (so the token's
        fingerprint check authorises the exact request before any
        side effect) and only then applies the queue decision. When
        that decision fails — empty queue, stale head — the token
        must survive for retry, so the route releases it again here.
        Releases only a token marked used; unknown, unused, or
        already-released tokens change nothing and return False.

        Merge note (OPT-5 + OPT-9): the release goes through the
        same locked read-modify-write as consume (D-OPT9-3) instead
        of the old in-memory ``_persist()`` — otherwise a concurrent
        writer's tokens could be clobbered by the release.
        """
        token_hash = _hash_token(raw_token or "")
        if not self.store_path:
            token = next((t for t in self._tokens if t.token_hash == token_hash), None)
            if token is None or not token.used:
                return False
            token.used = False
            return True

        def _mutate(raw: Any) -> tuple[list[dict[str, Any]], bool]:
            tokens = _tokens_from_raw(raw)
            token = next((t for t in tokens if t.token_hash == token_hash), None)
            if token is None or not token.used:
                return [t.to_dict() for t in tokens], False
            token.used = False
            return [t.to_dict() for t in tokens], True

        new_raw, released = atomic_update(self.store_path, _mutate, default=[])
        self._tokens = _tokens_from_raw(new_raw)
        return released
