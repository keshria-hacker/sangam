"""account_security.py — P7-2 security foundation: personal API tokens
(PATs) + TOTP two-factor authentication.

Pattern source (Phase 7 survey): scoped personal access tokens and
authenticator-app 2FA with recovery codes are the convergence point of
the peer workspaces. Ideas only — this is Sangam's own code, stdlib
TOTP (RFC 4226 HOTP / RFC 6238 TOTP via hmac+hashlib+base64, no new
dependency), no peer names or branding in the product.

Decisions (D-P72-1…D-P72-6):

* D-P72-1 Scopes are ``read`` / ``chat`` / ``admin-lite`` (union when a
  token carries several). ``read`` = safe methods only. ``chat`` =
  read + create a chat, append messages, stream a reply, feedback.
  ``chat`` also spends through the P7-4 ``/v1`` gateway (read may only
  list its models). ``admin-lite`` = the rest of the API *except* account-security
  management: a PAT can never mint/revoke tokens, touch TOTP, set or
  test provider keys, manage paired devices, or call /auth/* (except
  GET /auth/me). A leaked token therefore cannot make itself permanent
  or widen its own reach.
* D-P72-2 PATs are shown exactly once at creation and stored only as a
  SHA-256 hash (the session/device-token pattern); a short prefix is
  kept so the owner can tell tokens apart in the list. Revocation and
  expiry are explicit states (401 ``token_revoked`` / ``token_expired``,
  machine-readable like the device-token details). ``last_used_at`` is
  touched best-effort — a failed write never fails the request.
* D-P72-3 The TOTP secret is stored Fernet-encrypted (the ProviderKey
  pattern, ``security.encrypt_field``), never in the clear. Enrolment
  creates a *pending* credential; it only becomes active after a valid
  code is presented, and that presentation also mints the recovery
  codes (shown once, stored SHA-256-hashed, single-use).
* D-P72-4 Replay protection: the last accepted counter is stored, so
  the same 30-second code cannot be used twice (verify-then-login with
  one code fails; the next window's code is accepted via the ±1 step
  tolerance for clock drift).
* D-P72-5 Code attempts are rate-limited. Login code attempts ride the
  existing login lockout bucket (a missing/wrong code does not reset
  it); enrol-verify/disable attempts get their own per-account bucket.
  All secret comparisons are constant-time (``hmac.compare_digest``)
  or hash lookups.
* D-P72-6 Password reset is account recovery: it clears TOTP and
  revokes every PAT (the paired-device precedent), so a reset cannot
  leave a stolen token or a lost authenticator locking the owner out.

Tables live here on the shared ``Base`` metadata (the ``gotify.py``
precedent); ``database.init_db``/``reset_db`` import this module so
``create_all`` registers them, and the Alembic revision mirrors them.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import re
import secrets
import struct
import time
import uuid
from datetime import UTC, datetime
from urllib.parse import quote

from sqlalchemy import DateTime, LargeBinary, String, Text, delete, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base
from .security import decrypt_field, encrypt_field
from .token_hash import hash_token

# ---------------------------------------------------------------------------
# Personal API tokens
# ---------------------------------------------------------------------------

PAT_PREFIX = "sg_pat_"
PAT_SCOPES = ("read", "chat", "notify", "admin-lite")
PAT_PREFIX_LEN = 12  # "sg_pat_" + 5 chars — enough to tell tokens apart

_SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})

# Paths a PAT may never use, whatever its scopes (D-P72-1). Matched
# against the API-relative path ("/api" / "/api/v1" stripped).
_PAT_ALWAYS_BLOCKED_PREFIXES = (
    "/security/api-tokens",
    "/security/totp",
)
# Provider-key mutation/test and device management are session-only.
_PAT_BLOCKED_MUTATION_PATTERNS = (
    # Legacy single key, its test, and the P7-5 key pool (add/replace/
    # re-enable/remove) are all session-only.
    re.compile(r"^/settings/providers/[^/]+/keys?(/.*)?$"),
    re.compile(r"^/devices(/|$)"),
    # P7-4: gateway aliases are account configuration, not chat.
    re.compile(r"^/gateway/aliases$"),
    # P7-12: programmatic code runs + credential-bearing OpenAPI tool
    # servers are session-only, whatever the token's scopes.
    re.compile(r"^/tools(/|$)"),
    # P8-EXT-1: declarative actions/filters are account configuration;
    # a chat-scoped key must not weaken the owner's redact filters.
    re.compile(r"^/ext(/|$)"),
)

# Extra writes the "chat" scope allows on top of read.
_CHAT_SCOPE_WRITES = (
    re.compile(r"^/chat/stream$"),
    re.compile(r"^/chats$"),
    re.compile(r"^/chats/[^/]+/messages$"),
    re.compile(r"^/messages/[^/]+/feedback$"),
)


class PersonalApiToken(Base):
    """One personal API token. ``token_hash`` is all the server stores
    of the secret — the raw token is returned once, at creation."""

    __tablename__ = "personal_api_tokens"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    name: Mapped[str] = mapped_column(String(80))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    prefix: Mapped[str] = mapped_column(String(16))
    scopes_json: Mapped[str] = mapped_column(Text, default='["read"]')
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(UTC))
    expires_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True, default=None)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True, default=None)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True, default=None)


def new_pat_id() -> str:
    return f"pat-{uuid.uuid4().hex[:12]}"


def issue_pat() -> str:
    return PAT_PREFIX + secrets.token_urlsafe(32)


def is_pat(token: str) -> bool:
    return token.startswith(PAT_PREFIX)


def api_relative_path(path: str) -> str:
    """Strip the API mount prefix (``/api`` or ``/api/v1``)."""
    for prefix in ("/api/v1", "/api"):
        if path == prefix:
            return "/"
        if path.startswith(prefix + "/"):
            return path[len(prefix):]
    return path


def pat_allows(scopes: list[str], method: str, path: str) -> bool:
    """Scope check for one request (D-P72-1). ``path`` is the full
    request path; the API mount prefix is stripped here."""
    rel = api_relative_path(path)
    method = method.upper()

    # Account-security management is session-only, for every scope.
    if rel.startswith(_PAT_ALWAYS_BLOCKED_PREFIXES):
        return False
    if rel.startswith("/auth/"):
        return method == "GET" and rel == "/auth/me"
    if method not in _SAFE_METHODS and any(
        pattern.match(rel) for pattern in _PAT_BLOCKED_MUTATION_PATTERNS
    ):
        return False

    # P7-4 ONE SANGAM KEY gateway (/v1 at the app root, not /api):
    # deliberate scope rules — any scope may list models, but spending
    # (chat completions, embeddings) needs "chat" or "admin-lite"; a
    # read-only token can never spend the account's provider keys.
    if rel == "/v1" or rel.startswith("/v1/") \
            or rel == "/v1beta" or rel.startswith("/v1beta/"):
        if method in _SAFE_METHODS:
            return True
        return "chat" in scopes or "admin-lite" in scopes
    # P8-CONN-1 Ollama inbound (exact full paths at the app root, not
    # the /api/v1 Sangam API): same spend rule as /v1.
    if path in ("/api/tags", "/api/version", "/api/chat", "/api/generate"):
        if method in _SAFE_METHODS:
            return True
        return "chat" in scopes or "admin-lite" in scopes

    if method in _SAFE_METHODS:
        return True  # every scope includes read
    # P7-17: the notify scope may ONLY post into the owner's inbox
    # (native notification ingress) — nothing else writes.
    if rel == "/notify" and method == "POST":
        return "notify" in scopes or "admin-lite" in scopes
    if "admin-lite" in scopes:
        return True
    return (
        "chat" in scopes
        and method == "POST"
        and any(pattern.match(rel) for pattern in _CHAT_SCOPE_WRITES)
    )


# ---------------------------------------------------------------------------
# TOTP (RFC 4226 / RFC 6238, stdlib only)
# ---------------------------------------------------------------------------

TOTP_STEP_SECONDS = 30
TOTP_DIGITS = 6
TOTP_WINDOW = 1  # accept ±1 step for clock drift
RECOVERY_CODE_COUNT = 8
ISSUER = "Sangam"


class TotpCredential(Base):
    """One account's TOTP credential. ``enabled`` flips only after a
    valid code proves the authenticator was set up (pending enrolment
    rows have ``enabled=False`` and never gate login)."""

    __tablename__ = "totp_credentials"

    user_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    secret_encrypted: Mapped[bytes] = mapped_column(LargeBinary)
    enabled: Mapped[bool] = mapped_column(default=False)
    last_counter: Mapped[int | None] = mapped_column(nullable=True, default=None)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(UTC))
    enabled_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True, default=None)


class TotpRecoveryCode(Base):
    """One single-use recovery code, stored SHA-256-hashed only."""

    __tablename__ = "totp_recovery_codes"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    code_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    used_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True, default=None)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(UTC))


def generate_totp_secret() -> str:
    """160-bit secret, base32 without padding (authenticator standard)."""
    return base64.b32encode(secrets.token_bytes(20)).decode("ascii").rstrip("=")


def _hotp(secret_b32: str, counter: int) -> str:
    padded = secret_b32.upper() + "=" * (-len(secret_b32) % 8)
    key = base64.b32decode(padded)
    digest = hmac.new(key, struct.pack(">Q", counter), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    value = struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7FFFFFFF
    return f"{value % (10 ** TOTP_DIGITS):0{TOTP_DIGITS}d}"


def totp_code_at(secret_b32: str, at_seconds: float) -> str:
    """The code for a Unix timestamp (RFC 6238; pinned by test vectors)."""
    return _hotp(secret_b32, int(at_seconds // TOTP_STEP_SECONDS))


def match_totp_counter(
    secret_b32: str,
    code: str,
    *,
    at_seconds: float | None = None,
    last_counter: int | None = None,
) -> int | None:
    """Return the matched counter for ``code`` within the ±window, or
    None. Counters at or below ``last_counter`` are replays and never
    match (D-P72-4). Comparison is constant-time."""
    candidate = (code or "").strip().replace(" ", "")
    if len(candidate) != TOTP_DIGITS or not candidate.isdigit():
        return None
    now = time.time() if at_seconds is None else at_seconds
    current = int(now // TOTP_STEP_SECONDS)
    matched: int | None = None
    for delta in range(-TOTP_WINDOW, TOTP_WINDOW + 1):
        counter = current + delta
        if hmac.compare_digest(_hotp(secret_b32, counter), candidate):
            matched = counter
    if matched is None:
        return None
    if last_counter is not None and matched <= last_counter:
        return None
    return matched


def otpauth_uri(secret_b32: str, account: str) -> str:
    """The otpauth:// URI authenticator apps scan (QR payload)."""
    label = quote(f"{ISSUER}:{account}", safe="")
    return (
        f"otpauth://totp/{label}?secret={secret_b32}"
        f"&issuer={quote(ISSUER, safe='')}&algorithm=SHA1"
        f"&digits={TOTP_DIGITS}&period={TOTP_STEP_SECONDS}"
    )


def encrypt_secret(secret_b32: str) -> bytes:
    return encrypt_field(secret_b32)


def decrypt_secret(ciphertext: bytes) -> str:
    return decrypt_field(ciphertext)


# ---------------------------------------------------------------------------
# Recovery codes
# ---------------------------------------------------------------------------

# Crockford-ish alphabet without look-alikes (0/O, 1/I/L).
_RECOVERY_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"


def generate_recovery_codes(count: int = RECOVERY_CODE_COUNT) -> list[str]:
    """Human-typable one-time codes, ``XXXX-XXXX`` (shown once)."""
    codes = []
    for _ in range(count):
        raw = "".join(secrets.choice(_RECOVERY_ALPHABET) for _ in range(8))
        codes.append(f"{raw[:4]}-{raw[4:]}")
    return codes


def normalize_recovery_code(code: str) -> str:
    return (code or "").strip().upper().replace("-", "").replace(" ", "")


def recovery_code_hash(code: str) -> str:
    return hash_token(normalize_recovery_code(code))


def looks_like_recovery_code(code: str) -> bool:
    normalized = normalize_recovery_code(code)
    return len(normalized) == 8 and all(c in _RECOVERY_ALPHABET for c in normalized)


# ---------------------------------------------------------------------------
# DB helpers shared by the routes and auth.py (login / password reset)
# ---------------------------------------------------------------------------

async def get_totp_credential(db: AsyncSession, user_id: str) -> TotpCredential | None:
    return await db.get(TotpCredential, user_id)


async def verify_totp_or_recovery(
    db: AsyncSession, credential: TotpCredential, code: str
) -> bool:
    """Check a presented code against an enabled credential.

    A TOTP code advances ``last_counter`` (replay protection); a
    recovery code is consumed exactly once. Commits on success so the
    consumption survives whatever the caller does next. Returns False
    for any mismatch — callers must not distinguish the two kinds in
    error messages.
    """
    candidate = (code or "").strip()
    if looks_like_recovery_code(candidate):
        row = await db.scalar(
            select(TotpRecoveryCode).where(
                TotpRecoveryCode.user_id == credential.user_id,
                TotpRecoveryCode.code_hash == recovery_code_hash(candidate),
                TotpRecoveryCode.used_at.is_(None),
            )
        )
        if row is None:
            return False
        row.used_at = datetime.now(UTC)
        await db.commit()
        return True
    try:
        secret = decrypt_secret(credential.secret_encrypted)
    except Exception:
        return False
    counter = match_totp_counter(
        secret, candidate, last_counter=credential.last_counter
    )
    if counter is None:
        return False
    credential.last_counter = counter
    await db.commit()
    return True


async def clear_totp(db: AsyncSession, user_id: str) -> None:
    """Remove the credential and every recovery code (disable / reset)."""
    await db.execute(delete(TotpRecoveryCode).where(TotpRecoveryCode.user_id == user_id))
    await db.execute(delete(TotpCredential).where(TotpCredential.user_id == user_id))


async def revoke_all_pats(db: AsyncSession, user_id: str) -> None:
    """Revoke every live PAT for the account (password reset, D-P72-6).
    Caller commits."""
    rows = (
        await db.execute(
            select(PersonalApiToken).where(
                PersonalApiToken.user_id == user_id,
                PersonalApiToken.revoked_at.is_(None),
            )
        )
    ).scalars().all()
    now = datetime.now(UTC)
    for row in rows:
        row.revoked_at = now
