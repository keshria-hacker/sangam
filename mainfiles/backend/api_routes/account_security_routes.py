"""api_routes/account_security_routes.py — P7-2: personal API tokens +
TOTP 2FA management (Settings → Security).

Session-only surface: ``pat_allows`` blocks every PAT from these paths
whatever its scopes, so a leaked token cannot mint successors or
disable the second factor. Wrong-owner ids are 404, never 403 — the
existence of another account's token is not disclosed.
"""

from __future__ import annotations

import hmac
import json
import uuid
from datetime import UTC, datetime, timedelta

from backend.account_security import (
    PAT_PREFIX_LEN,
    PAT_SCOPES,
    PersonalApiToken,
    TotpCredential,
    TotpRecoveryCode,
    clear_totp,
    decrypt_secret,
    encrypt_secret,
    generate_recovery_codes,
    generate_totp_secret,
    get_totp_credential,
    issue_pat,
    match_totp_counter,
    new_pat_id,
    otpauth_uri,
    recovery_code_hash,
    verify_totp_or_recovery,
)
from backend.auth import _hash_password, get_current_user
from backend.database import get_db
from backend.ratelimit_redis import get_rate_limit_store
from backend.security import EncryptionError
from backend.token_hash import hash_token
from fastapi import Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from .common import router

# Code/password attempts on the management endpoints (D-P72-5): each
# attempt counts, success resets — the login-lockout shape.
TOTP_ATTEMPT_LIMIT = 5
TOTP_ATTEMPT_WINDOW_S = 900


class ApiTokenCreateIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    scopes: list[str] = Field(min_length=1, max_length=3)
    expires_in_days: int | None = Field(default=None, ge=1, le=3650)


class TotpEnrollIn(BaseModel):
    password: str = Field(min_length=1, max_length=256)


class TotpVerifyIn(BaseModel):
    # RAP-B: room for a labelled code paste; cleaned exact.
    code: str = Field(min_length=1, max_length=128)


class TotpDisableIn(BaseModel):
    password: str = Field(min_length=1, max_length=256)
    # RAP-B: room for a labelled code paste; cleaned exact.
    code: str = Field(min_length=1, max_length=128)


def _as_aware(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=UTC)


def _iso(dt: datetime | None) -> str | None:
    aware = _as_aware(dt)
    return aware.isoformat() if aware else None


def _token_out(row: PersonalApiToken) -> dict:
    # Never the token, never its hash — prefix only (D-P72-2).
    # P29-PERF: a corrupt/deep-nested stored blob degrades instead
    # of 500ing the token list. FIX25-SEC: it degrades to no
    # scopes, matching enforcement in auth.py — showing "read"
    # for a token that is enforced as scopeless would mislead
    # the owner about what the token can do.
    try:
        scopes = json.loads(row.scopes_json or "[]")
    except (ValueError, TypeError, RecursionError):
        scopes = []
    if not isinstance(scopes, list):
        scopes = []
    return {
        "id": row.id,
        "name": row.name,
        "prefix": row.prefix,
        "scopes": scopes,
        "created_at": _iso(row.created_at),
        "expires_at": _iso(row.expires_at),
        "last_used_at": _iso(row.last_used_at),
        "revoked_at": _iso(row.revoked_at),
    }


async def _check_attempt_budget(user_id: str) -> str:
    store = await get_rate_limit_store()
    key = f"totp_attempt:{user_id}"
    allowed, _ = await store.check_limit(key, TOTP_ATTEMPT_LIMIT, TOTP_ATTEMPT_WINDOW_S)
    if not allowed:
        raise HTTPException(
            status_code=429,
            detail="Too many attempts. Please try again later.",
        )
    return key


async def _reset_attempt_budget(key: str) -> None:
    store = await get_rate_limit_store()
    await store.reset_limit(key)


def _password_ok(user, password: str) -> bool:
    # RAH-B: a pasted edge space is not part of the password
    # (exact stored password always works; wrong still refuses).
    if hmac.compare_digest(
            user.password_hash, _hash_password(password, user.password_salt)):
        return True
    trimmed = password.strip()
    return bool(trimmed and trimmed != password and hmac.compare_digest(
        user.password_hash, _hash_password(trimmed, user.password_salt)))


# ---------------------------------------------------------------------------
# Personal API tokens
# ---------------------------------------------------------------------------


@router.post("/security/api-tokens", status_code=201)
async def create_api_token(
    payload: ApiTokenCreateIn,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    scopes = list(dict.fromkeys(payload.scopes))  # dedupe, keep order
    unknown = [scope for scope in scopes if scope not in PAT_SCOPES]
    if unknown:
        raise HTTPException(
            status_code=422,
            detail=f"Unknown scope(s): {', '.join(unknown)}. "
            f"Valid scopes: {', '.join(PAT_SCOPES)}.",
        )
    raw = issue_pat()
    row = PersonalApiToken(
        id=new_pat_id(),
        user_id=user.id,
        name=payload.name.strip(),
        token_hash=hash_token(raw),
        prefix=raw[:PAT_PREFIX_LEN],
        scopes_json=json.dumps(scopes),
        expires_at=(
            datetime.now(UTC) + timedelta(days=payload.expires_in_days)
            if payload.expires_in_days
            else None
        ),
    )
    db.add(row)
    await db.commit()
    # The raw token appears in this response only — never again.
    return {**_token_out(row), "token": raw}


@router.get("/security/api-tokens")
async def list_api_tokens(
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    # FIX50-D: light columns — _token_out never reads the token
    # hash, but the full entity hauled it for every token.
    rows = (
        await db.execute(
            select(PersonalApiToken.id, PersonalApiToken.name,
                   PersonalApiToken.prefix,
                   PersonalApiToken.scopes_json,
                   PersonalApiToken.created_at,
                   PersonalApiToken.expires_at,
                   PersonalApiToken.last_used_at,
                   PersonalApiToken.revoked_at)
            .where(PersonalApiToken.user_id == user.id)
            .order_by(PersonalApiToken.created_at.desc())
        )
    ).all()
    return {"tokens": [_token_out(row) for row in rows]}


@router.delete("/security/api-tokens/{token_id}", status_code=204)
async def revoke_api_token(
    token_id: str,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    row = await db.scalar(
        select(PersonalApiToken).where(
            PersonalApiToken.id == token_id,
            PersonalApiToken.user_id == user.id,
        )
    )
    if row is None:
        raise HTTPException(status_code=404, detail="That access key could not be found.")
    if row.revoked_at is None:
        row.revoked_at = datetime.now(UTC)
        await db.commit()


# ---------------------------------------------------------------------------
# TOTP two-factor authentication
# ---------------------------------------------------------------------------


@router.get("/security/totp")
async def totp_status(
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    credential = await get_totp_credential(db, user.id)
    remaining = 0
    if credential is not None and credential.enabled:
        remaining = await db.scalar(
            select(func.count())
            .select_from(TotpRecoveryCode)
            .where(
                TotpRecoveryCode.user_id == user.id,
                TotpRecoveryCode.used_at.is_(None),
            )
        )
    return {
        "enabled": bool(credential and credential.enabled),
        "pending": bool(credential and not credential.enabled),
        "recovery_codes_remaining": int(remaining or 0),
    }


@router.post("/security/totp/enroll")
async def totp_enroll(
    payload: TotpEnrollIn,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """Start (or restart) enrolment. Password-gated so a hijacked
    session alone cannot attach an attacker's authenticator. Returns
    the secret + otpauth URI once; nothing gates login until verify."""
    key = await _check_attempt_budget(user.id)
    if not _password_ok(user, payload.password):
        raise HTTPException(status_code=401, detail="Invalid password")
    credential = await get_totp_credential(db, user.id)
    if credential is not None and credential.enabled:
        raise HTTPException(
            status_code=409,
            detail="Two-factor authentication is already enabled. "
            "Disable it before enrolling a new authenticator.",
        )
    secret = generate_totp_secret()
    try:
        encrypted = encrypt_secret(secret)
    except EncryptionError:
        raise HTTPException(
            status_code=503,
            # P51B14-B: plain words, not the env-var name.
            detail="Sangam's master key is not set up yet, so "
            "the authenticator secret cannot be stored safely.",
        ) from None
    if credential is None:
        credential = TotpCredential(user_id=user.id, secret_encrypted=encrypted)
        db.add(credential)
    else:
        # Restarting a pending enrolment replaces the secret outright.
        credential.secret_encrypted = encrypted
        credential.last_counter = None
        credential.created_at = datetime.now(UTC)
    await db.commit()
    await _reset_attempt_budget(key)
    return {
        "secret": secret,
        "otpauth_uri": otpauth_uri(secret, user.username),
        "issuer": "Sangam",
        "account": user.username,
    }


@router.post("/security/totp/verify")
async def totp_verify(
    payload: TotpVerifyIn,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """Prove the authenticator works; enables 2FA and mints the
    recovery codes (shown in this response only)."""
    key = await _check_attempt_budget(user.id)
    credential = await get_totp_credential(db, user.id)
    if credential is None or credential.enabled:
        raise HTTPException(
            status_code=409, detail="No pending authenticator enrolment to verify."
        )
    try:
        secret = decrypt_secret(credential.secret_encrypted)
    except EncryptionError:
        raise HTTPException(
            status_code=503,
            # P51B15-B: the verify twin of the enrolment
            # message fixed in batch 14 still named the raw
            # environment variable to the customer.
            detail="The stored authenticator secret can no longer "
            "be read. Enrol again to set up a new one.",
        ) from None
    counter = match_totp_counter(secret, payload.code, last_counter=credential.last_counter)
    if counter is None:
        raise HTTPException(status_code=401, detail="Invalid authentication code")
    credential.enabled = True
    credential.enabled_at = datetime.now(UTC)
    credential.last_counter = counter
    codes = generate_recovery_codes()
    for code in codes:
        db.add(TotpRecoveryCode(
            id=f"rc-{uuid.uuid4().hex[:12]}",
            user_id=user.id,
            code_hash=recovery_code_hash(code),
        ))
    await db.commit()
    await _reset_attempt_budget(key)
    return {"enabled": True, "recovery_codes": codes}


@router.post("/security/totp/disable")
async def totp_disable(
    payload: TotpDisableIn,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """Disable 2FA. Requires password AND a valid code (TOTP or a
    recovery code) — either factor alone is not enough."""
    key = await _check_attempt_budget(user.id)
    credential = await get_totp_credential(db, user.id)
    if credential is None or not credential.enabled:
        raise HTTPException(
            status_code=409, detail="Two-factor authentication is not enabled."
        )
    if not _password_ok(user, payload.password):
        raise HTTPException(status_code=401, detail="Invalid password")
    if not await verify_totp_or_recovery(db, credential, payload.code):
        raise HTTPException(status_code=401, detail="Invalid authentication code")
    await clear_totp(db, user.id)
    await db.commit()
    await _reset_attempt_budget(key)
    return {"enabled": False}
