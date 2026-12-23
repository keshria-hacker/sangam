"""preview_tokens.py — signed, single-use preview tokens (SB-07).

Untrusted definitions (imported skills, OpenAPI specs) are previewed
first and applied second. The preview the owner saw must be the thing
that gets applied, so the preview endpoint mints a token that binds:

* the owning account (a token minted for one account is useless to
  another, and useless to a PAT / paired device — the routes that
  mint and redeem these are session-only),
* a digest of exactly what was previewed (file manifest, operation
  set, destination host — computed server-side, never client-echoed
  free text),
* an expiry (15 minutes) and a single-use nonce: redeeming burns it,
  so a captured token cannot be replayed for a second install.

The signature is HMAC-SHA256 keyed from the master key (the
connectors state-token precedent); with no master key configured an
in-process random key is used, which is fine because outstanding
previews are short-lived by design.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import threading
import time
from typing import Any

PREVIEW_TTL_SECONDS = 900
_MAX_OUTSTANDING = 512

_FALLBACK_KEY = secrets.token_bytes(32)
_lock = threading.Lock()
_outstanding: dict[str, float] = {}  # nonce -> expiry


def _key() -> bytes:
    try:
        from .config import settings

        raw = settings.MASTER_KEY or ""
    except Exception:  # noqa: BLE001 — config must not break previews
        raw = ""
    if not raw:
        return _FALLBACK_KEY
    return hashlib.sha256(b"sangam-preview:" + raw.encode()).digest()


def digest_of(payload: Any) -> str:
    """Canonical digest of a JSON-able preview payload."""
    canonical = json.dumps(payload, sort_keys=True, default=str,
                           separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def mint_preview_token(*, kind: str, user_id: str, digest: str) -> str:
    """Mint a signed token binding ``digest`` to ``user_id``/``kind``."""
    nonce = secrets.token_urlsafe(18)
    expiry = time.time() + PREVIEW_TTL_SECONDS
    body = {"kind": kind, "user": user_id, "digest": digest,
            "nonce": nonce, "exp": expiry}
    raw = json.dumps(body, sort_keys=True, separators=(",", ":")).encode()
    sig = hmac.new(_key(), raw, hashlib.sha256).hexdigest()
    with _lock:
        now = time.time()
        for stale in [n for n, exp in _outstanding.items() if exp <= now]:
            _outstanding.pop(stale, None)
        while len(_outstanding) >= _MAX_OUTSTANDING:
            _outstanding.pop(next(iter(_outstanding)), None)
        _outstanding[nonce] = expiry
    return base64.urlsafe_b64encode(raw).decode().rstrip("=") + "." + sig


def redeem_preview_token(token: Any, *, kind: str, user_id: str,
                         digest: str) -> bool:
    """True exactly once, for the exact preview that was minted.

    Any mismatch — wrong account, wrong kind, changed digest,
    expired, replayed, forged — is False. A failed redeem does not
    burn the nonce (a typo'd digest must not DoS the real preview);
    a successful one always does.
    """
    if not isinstance(token, str) or "." not in token:
        return False
    encoded, _, sig = token.partition(".")
    try:
        raw = base64.urlsafe_b64decode(
            encoded + "=" * (-len(encoded) % 4))
        body = json.loads(raw)
    except (ValueError, RecursionError):
        return False
    if not isinstance(body, dict):
        return False
    expected = hmac.new(_key(), raw, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig, expected):
        return False
    if body.get("kind") != kind or body.get("user") != user_id \
            or body.get("digest") != digest:
        return False
    nonce = body.get("nonce")
    expiry = body.get("exp")
    if not isinstance(nonce, str) or not isinstance(expiry, (int, float)):
        return False
    if expiry <= time.time():
        return False
    with _lock:
        if _outstanding.pop(nonce, None) is None:
            return False  # replayed, evicted, or minted pre-restart
    return True


def require_session(request: Any) -> None:
    """Session-only gate for untrusted-definition surfaces (SB-07).

    A PAT or paired-device token must never import/install/enable
    untrusted definitions, however it was scoped. Raises HTTP 403.
    Routes behind ``get_current_user`` carry ``request.state.auth_kind``
    (auth.py); a missing kind fails closed.
    """
    from fastapi import HTTPException

    if getattr(getattr(request, "state", None), "auth_kind", None) \
            != "session":
        raise HTTPException(
            status_code=403,
            detail="This needs your signed-in session on this "
                   "computer — an access key or paired phone cannot "
                   "import or install tool definitions.")
