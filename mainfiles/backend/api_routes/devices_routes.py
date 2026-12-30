"""api_routes/devices_routes.py — LAN device pairing + management.

Batch 6 built the pairing core; P7-2b wires the phone flow end to end:
the QR encodes a URL (``/pair#s=<128-bit secret>``, fragment never
reaches the server), the phone presents the secret (or the 6-digit
code manually) to ``/pairing/request``, and host approval binds to
that requesting device (name/IP/UA shown on the laptop) — approve is
refused from ``pending``. Claim is poll-style: 202 waiting / 403
denied / 200 exactly once, issuing the device token as an HttpOnly
cookie (never in the JSON body, so JS/XSS cannot read it).

Rate limits count FAILURES only (peek-then-record): waiting polls are
free (the old claim limit counted polls and locked a correct phone
out in ~10 s). Per-IP 5 failures/15 min, global 20/15 min across IPs,
per-pairing 10 failed presentations burn the pairing, claim polls get
a generous 60/min bucket keyed by pairing.

  POST   /devices/pairing/start            host; LAN_ENABLED must be on
  GET    /devices/pairing                  host; pairing list (codes host-only)
  GET    /devices/pairing/{pairing_id}     host; status
  POST   /devices/pairing/{pairing_id}/approve  host; only from requested
  POST   /devices/pairing/{pairing_id}/deny     host; pending/requested
  POST   /devices/pairing/request          public; {secret|code, device_name}
  POST   /devices/pairing/claim            public; poll -> cookie once
  GET    /devices                        host; paired devices
  DELETE /devices/{device_id}            host; revoke one device
  POST   /devices/revoke-all             host; revoke all devices
  GET    /devices/lan                    host; LAN IPs + bind/TLS state
  GET    /devices/discovery              host; mDNS status/peers
  GET    /devices/cert                   host; cert fingerprint
  POST   /devices/cert/regenerate        host; new cert + revoke-all

Error honesty: an unverified secret/code always gets the same generic
404 (no existence oracle). Only a caller who proved possession of the
secret/code learns waiting/denied — the phone needs that distinction.
LAN-off request/claim also fails generically (and LanGateMiddleware
darkens the whole non-loopback surface before routing).
"""
from __future__ import annotations

import asyncio
import secrets
from datetime import UTC, datetime

from fastapi import Depends, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth import (
    AUTH_COOKIE_NAME,
    CSRF_COOKIE_NAME,
    _hash_token,
    _issue_csrf_token,
    _issue_token,
    get_current_user,
)
from ..conditional_json import conditional_json
from ..contracts import redact_error_message
from ..database import get_db
from ..lan_pairing import (
    CLAIM_FAIL_LIMIT,
    CLAIM_FAIL_WINDOW_S,
    CLAIM_GLOBAL_FAIL_LIMIT,
    DEVICE_TOKEN_TTL,
    PAIRING_BURN_LIMIT,
    PAIRING_START_LIMIT,
    PAIRING_START_WINDOW_S,
    PAIRINGS,
    POLL_LIMIT,
    POLL_WINDOW_S,
    PairedDevice,
    PendingPairing,
    Pairing,
    as_aware,
    bound_host,
    cert_info,
    clean_pair_code,
    create_pairing,
    desktop_app,
    expire_all_pairings,
    find_pairing_by_code,
    find_pairing_by_secret,
    generate_cert,
    is_loopback_host,
    lan_flags_from_blob,
    lan_ipv4_addresses,
    lan_only_virtual,
    sync_lan_marker,
    tls_serving,
)
from ..models import UserPreference
from ..ratelimit_redis import get_rate_limit_store
from .common import public_router, router

_GENERIC_FAILURE = "invalid or expired code"
_LIVE = ("pending", "requested", "approved")


# P31-PERF: bounded, strict pairing inputs. These endpoints are the
# public phone front door; an unbounded secret/code/device_name was
# hashed, queried and (for device_name) persisted whole, and unknown
# fields were silently dropped. Real values are tiny (128-bit secret
# ~22 chars, 6-digit code, device_name column is String(200)), so
# anything past these bounds is a plain 422 before any DB work.
class PairingStartIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    device_name: str | None = Field(default=None, max_length=200)


class PairingPresentIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    pairing_id: str | None = Field(default=None, max_length=128)
    secret: str | None = Field(default=None, max_length=256)
    # RAP-B: room for a labelled code paste; cleaned exact.
    code: str | None = Field(default=None, max_length=128)
    device_name: str | None = Field(default=None, max_length=200)


async def _lan_flags(db: AsyncSession, user_id: str) -> tuple[bool, bool]:
    pref = await db.get(UserPreference, user_id)
    return lan_flags_from_blob(pref.settings_json if pref else None)


async def _lan_enabled(db: AsyncSession, user_id: str) -> bool:
    return (await _lan_flags(db, user_id))[0]


def _client_ip(request: Request) -> str:
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


async def _persist_pairing(db: AsyncSession, pairing: Pairing) -> None:
    """Upsert the pairing row (hashes only — never raw code/secret)."""
    row = await db.get(PendingPairing, pairing.pairing_id)
    if row is None:
        if pairing.code_hash() is None:
            return
        row = PendingPairing(
            pairing_id=pairing.pairing_id,
            user_id=pairing.user_id,
            device_name=pairing.device_name,
            code_hash=pairing.code_hash(),
            status=pairing.status,
            created_at=pairing.created_at,
            expires_at=pairing.expires_at,
            secret_hash=pairing.secret_hash(),
            requested_ip=pairing.requested_ip,
            requested_ua=pairing.requested_ua,
            failed_attempts=pairing.failed_attempts,
        )
        db.add(row)
    else:
        row.status = pairing.status
        row.device_name = pairing.device_name
        row.expires_at = pairing.expires_at
        row.secret_hash = pairing.secret_hash() or row.secret_hash
        row.requested_ip = pairing.requested_ip
        row.requested_ua = pairing.requested_ua
        row.failed_attempts = pairing.failed_attempts
    await db.commit()


async def _hydrate_pairing(db: AsyncSession, pairing_id: str,
                           user_id: str | None = None) -> Pairing | None:
    row = await db.get(PendingPairing, pairing_id)
    if row is None or (user_id is not None and row.user_id != user_id):
        return None
    pairing = Pairing.from_row(row)
    pairing.sweep()
    if pairing.status != row.status:
        row.status = pairing.status
        await db.commit()
    PAIRINGS[pairing.pairing_id] = pairing
    return pairing


async def _hydrate_pairings_for_user(db: AsyncSession, user_id: str) -> None:
    # P31-PERF: bounded hydration — the newest 100 rows, not every
    # pairing ever made (the list is a host status view; older rows
    # stay in the DB and hydrate individually by id/secret/code).
    result = await db.execute(
        select(PendingPairing).where(PendingPairing.user_id == user_id)
        .order_by(PendingPairing.created_at.desc()).limit(100)
    )
    for row in result.scalars().all():
        if row.pairing_id in PAIRINGS:
            continue
        pairing = Pairing.from_row(row)
        pairing.sweep()
        if pairing.status != row.status:
            row.status = pairing.status
        PAIRINGS[pairing.pairing_id] = pairing
    await db.commit()


async def _get_pairing(db: AsyncSession, pairing_id: str, user_id: str) -> Pairing:
    pairing = PAIRINGS.get(pairing_id)
    if pairing is not None:
        if pairing.user_id != user_id:
            raise HTTPException(status_code=404, detail="That pairing code was not found — it may have expired or already been used. Start a fresh pairing code and scan that one.")
        pairing.sweep()
        if pairing.status == "expired":
            await _persist_pairing(db, pairing)
        return pairing
    pairing = await _hydrate_pairing(db, pairing_id, user_id)
    if pairing is None:
        raise HTTPException(status_code=404, detail="That pairing code was not found — it may have expired or already been used. Start a fresh pairing code and scan that one.")
    return pairing


async def _resolve_presented(
    db: AsyncSession, payload: PairingPresentIn
) -> tuple[Pairing | None, bool]:
    """Find the pairing a phone is presenting for and verify the
    secret/code. Returns (pairing, verified); pairing may be non-None
    with verified=False only when addressed by pairing_id (the burn
    counter's target)."""
    secret = (payload.secret or "").strip()
    # RAJ-B: grouped typing ("123-456") means the same digits,
    # in the DB hash lookup and rehydration too.
    code = clean_pair_code(payload.code)
    if payload.pairing_id:
        pairing = PAIRINGS.get(payload.pairing_id)
        if pairing is None:
            pairing = await _hydrate_pairing(db, payload.pairing_id)
        if pairing is None:
            return None, False
        pairing.sweep()
        verified = pairing.verify_secret(secret) or pairing.verify_code(code)
        return pairing, verified
    if secret:
        pairing = find_pairing_by_secret(secret)
        if pairing is None:
            row = await db.scalar(select(PendingPairing).where(
                PendingPairing.secret_hash == _hash_token(secret)))
            if row is not None:
                pairing = Pairing.from_row(row)
                pairing.sweep()
                PAIRINGS[pairing.pairing_id] = pairing
        return pairing, pairing is not None
    if code:
        pairing = find_pairing_by_code(code)
        if pairing is None:
            row = await db.scalar(select(PendingPairing).where(
                PendingPairing.code_hash == _hash_token(code)))
            if row is not None:
                pairing = Pairing.from_row(row, code=code)
                pairing.sweep()
                PAIRINGS[pairing.pairing_id] = pairing
        return pairing, pairing is not None
    return None, False


async def _check_failure_budget(store, request: Request) -> None:
    """Failure-only limiting: peek, never record here. Waiting polls
    and successes are free; only _record_failure spends budget."""
    ip = _client_ip(request)
    if await store.is_limited(f"device_claim_fail:{ip}", CLAIM_FAIL_LIMIT, CLAIM_FAIL_WINDOW_S) \
            or await store.is_limited("device_claim_fail:global",
                                      CLAIM_GLOBAL_FAIL_LIMIT, CLAIM_FAIL_WINDOW_S):
        raise HTTPException(status_code=429,
                            detail="Too many incorrect pairing codes. Try again later.")


async def _record_failure(store, request: Request, db: AsyncSession,
                          pairing: Pairing | None) -> None:
    await store.record_hit(f"device_claim_fail:{_client_ip(request)}", CLAIM_FAIL_WINDOW_S)
    await store.record_hit("device_claim_fail:global", CLAIM_FAIL_WINDOW_S)
    if pairing is not None and pairing.status in _LIVE:
        pairing.failed_attempts += 1
        if pairing.failed_attempts >= PAIRING_BURN_LIMIT:
            pairing.status = "expired"  # burned: even the right secret dies
        await _persist_pairing(db, pairing)


def _pair_url_base(request: Request, ips: list[str] | None = None) -> str | None:
    """QR base URL from the best-ranked LAN address, or None when the
    laptop has no usable Wi-Fi address. Never 127.0.0.1/localhost:
    a QR encoding loopback opens nothing on a phone (P23-LINK)."""
    ips = lan_ipv4_addresses() if ips is None else ips
    if not ips:
        return None
    port = request.url.port or 8001
    scheme = "https" if tls_serving() else "http"
    return f"{scheme}://{ips[0]}:{port}"


# Plain-language reasons a phone provably cannot open the pairing
# page, checked before a QR is issued so the user is told what to fix
# instead of scanning a dead code (P23-LINK-DEVICE).
_PROBLEM_DETAILS = {
    "loopback_only": (
        "Sangam is only listening on this laptop, so a phone cannot open "
        "the pairing page. Close Sangam and start it again the usual way "
        "(start.bat or python start.py) — with LAN mode on, it now also "
        "listens on your Wi-Fi. On Windows, if asked, allow Python "
        "through the firewall on Private networks. Then scan a fresh code."),
    "no_lan_address": (
        "No Wi-Fi address was found on this laptop. Connect the laptop "
        "to your Wi-Fi (a VPN or virtual adapter alone is not enough), "
        "make sure the phone is on the same Wi-Fi, then try again."),
    "virtual_only": (
        "Only virtual network adapters were found on this laptop "
        "(for example VirtualBox, WSL or a VPN) — a phone on your "
        "Wi-Fi cannot reach those addresses. Connect the laptop to "
        "your Wi-Fi, keep the phone on the same Wi-Fi, then try again."),
    "tls_required_not_serving": (
        "Encrypted LAN (TLS) is required, but this server is not serving "
        "it yet, so the phone would be turned away. Generate a "
        "certificate below and restart Sangam, or turn off "
        "“Require encrypted LAN (TLS)” above."),
}

# P51B102-D: desktop wording. The desktop app is reopened, not
# started with start.bat, and it never serves TLS — telling its
# owner to generate a certificate and restart loops forever with
# no QR. Say what is true and give the one step that works.
_DESKTOP_PROBLEM_DETAILS = {
    "loopback_only": (
        "Sangam is only listening on this laptop, so a phone cannot open "
        "the pairing page. Close the Sangam app completely and open it "
        "again — with phone linking on, it now also listens on your "
        "Wi-Fi. On Windows, if the firewall asks, allow Sangam on "
        "Private networks. Then scan a fresh code."),
    "tls_required_not_serving": (
        "Encrypted LAN (TLS) is required, but the Sangam desktop app "
        "does not serve encrypted LAN, so the phone would be turned "
        "away and no QR is shown. Turn off “Require encrypted LAN "
        "(TLS)” above to pair over your Wi-Fi (that connection is "
        "not encrypted — anyone on the Wi-Fi can read it), or leave "
        "the requirement on and do not pair from the desktop app."),
}


def _problem_detail(problem: str) -> str:
    if desktop_app() and problem in _DESKTOP_PROBLEM_DETAILS:
        return _DESKTOP_PROBLEM_DETAILS[problem]
    return _PROBLEM_DETAILS[problem]


def _lan_problem(require_tls: bool, ips: list[str]) -> str | None:
    """Why pairing cannot work right now, or None. An unknown bind
    (direct uvicorn, tests) is not a problem — only a KNOWN loopback
    bind provably cannot be reached from a phone."""
    bound = bound_host()
    if bound is not None and is_loopback_host(bound):
        return "loopback_only"
    if not ips:
        return "no_lan_address"
    if lan_only_virtual():
        return "virtual_only"
    if require_tls and not tls_serving():
        return "tls_required_not_serving"
    return None


async def _present_or_fail(payload: PairingPresentIn, request: Request,
                           db: AsyncSession) -> Pairing:
    """Shared request/claim front door: budget peek, verify, LAN check.
    Raises generic 404 / 429; returns the verified pairing."""
    store = await get_rate_limit_store()
    await _check_failure_budget(store, request)
    pairing, verified = await _resolve_presented(db, payload)
    if pairing is None or not verified:
        await _record_failure(store, request, db, pairing)
        raise HTTPException(status_code=404, detail=_GENERIC_FAILURE)
    if not await _lan_enabled(db, pairing.user_id):
        # LAN off: generic failure, no oracle (LanGate already darkens
        # non-loopback; this covers loopback presentation too).
        raise HTTPException(status_code=404, detail=_GENERIC_FAILURE)
    return pairing


def _expires_in_seconds(pairing: Pairing) -> int:
    """Seconds left on the code, by the LAPTOP's clock (P51B123-D).

    The phone counted down to the server's ``expires_at`` using
    the phone's own clock: a phone clock minutes fast said
    "expired" while the code was live (and slow hid the real
    expiry). A duration needs no clock agreement."""
    left = (pairing.expires_at - datetime.now(UTC)).total_seconds()
    return max(0, int(left))


def _mark_requested(pairing: Pairing, payload: PairingPresentIn, request: Request) -> None:
    # P51B117-D: approval binds to the device the host saw. A
    # re-presentation after approval used to overwrite the name /
    # address / browser, so the token was minted for a different
    # identity than the one approved. Approved identity is frozen.
    # P51B123-D: freeze at the FIRST request, not at approval —
    # the host reads the waiting row and clicks Approve seconds
    # later; a re-presentation in between (a photographed QR, a
    # second phone) renamed the row under the host's eyes, so
    # the click approved a different device than the one read.
    # The phone's own waiting polls likewise cannot rewrite the
    # address/browser the host is looking at.
    if pairing.status != "pending":
        return
    pairing.status = "requested"
    if payload.device_name and payload.device_name.strip():
        pairing.device_name = payload.device_name.strip()[:200]
    pairing.requested_ip = _client_ip(request)
    pairing.requested_ua = (request.headers.get("user-agent") or "")[:512] or None


# ---------------------------------------------------------------------------
# Pairing lifecycle (host)
# ---------------------------------------------------------------------------

@router.post("/devices/pairing/start")
async def start_pairing(payload: PairingStartIn, request: Request,
                        db: AsyncSession = Depends(get_db),
                        user=Depends(get_current_user)):
    lan_on, require_tls = await _lan_flags(db, user.id)
    if not lan_on:
        raise HTTPException(status_code=403,
                            detail="LAN mode is off. Turn it on in Settings → Devices first.")
    ips = lan_ipv4_addresses()
    problem = _lan_problem(require_tls, ips)
    if problem:
        raise HTTPException(status_code=409, detail=_problem_detail(problem))
    store = await get_rate_limit_store()
    allowed, _ = await store.check_limit(
        f"device_pairing_start:{user.id}", PAIRING_START_LIMIT, PAIRING_START_WINDOW_S)
    if not allowed:
        raise HTTPException(status_code=429,
                            detail="Too many pairing codes started. Wait up to 15 minutes, then show a fresh QR code.")
    pairing = create_pairing(user.id, (payload.device_name or "Phone").strip() or "Phone")
    result = await db.execute(select(PendingPairing).where(
        PendingPairing.user_id == user.id,
        PendingPairing.status.in_(list(_LIVE))))
    now = datetime.now(UTC)
    live_hashes = {row.code_hash for row in result.scalars().all()
                   if as_aware(row.expires_at) is None or as_aware(row.expires_at) > now}
    while _hash_token(pairing.code) in live_hashes:
        pairing.code = f"{secrets.randbelow(900000) + 100000:06d}"
        pairing._code_hash = _hash_token(pairing.code)
    await _persist_pairing(db, pairing)
    # P51B102-D: a fingerprint is only a check when TLS is actually
    # serving. Over plain HTTP (always, in the desktop app) showing
    # one — and putting fp= in the QR — told the phone to compare a
    # certificate warning that can never appear.
    cert = cert_info()
    fingerprint = (cert["fingerprint_sha256"] or "") if tls_serving() else ""
    base = _pair_url_base(request, ips)
    # P51B117-D: TLS can be serving a certificate the phone will
    # reject for a named reason (expired since start, Wi-Fi address
    # changed since it was made, fingerprint unreadable). Say so
    # beside the QR instead of letting the scan fail unexplained.
    tls_warning = ""
    if tls_serving():
        state = cert.get("state")
        if state == "expired":
            tls_warning = ("The encrypted-LAN certificate has expired, so the phone "
                           "browser will warn or refuse. Regenerate the certificate "
                           "below (every device must pair again), restart Sangam, "
                           "then scan a fresh QR.")
        elif state in ("damaged", "unreadable", "missing") or not fingerprint:
            tls_warning = ("Sangam is serving encrypted LAN but its certificate "
                           "fingerprint could not be read here, so the phone warning "
                           "cannot be checked against this page. Do not proceed on "
                           "the phone until the certificate below loads cleanly.")
        elif state in ("not_yet_valid", "key_missing", "key_mismatch",
                       "key_damaged"):
            # P51B123-D: these states fell through with no warning
            # at all, yet the certificate on disk is not the one
            # being served (or not yet valid) — the fingerprint
            # beside the QR cannot match the phone's warning.
            tls_warning = ("The encrypted-LAN certificate on this laptop is not "
                           "valid as it stands (not yet valid, or its key is "
                           "missing, damaged or does not match), so the phone "
                           "warning may not match the fingerprint below. "
                           "Regenerate the certificate below (every device must "
                           "pair again), restart Sangam, then scan a fresh QR.")
        elif ips and ips[0] not in (cert.get("addresses") or []):
            # P51B123-D: an empty address list (no IP names in the
            # certificate) also mismatches the QR address; the old
            # truthiness check skipped the warning exactly then.
            tls_warning = ("The laptop Wi-Fi address changed since this certificate "
                           "was made, so the phone will warn the name does not match. "
                           "Compare the fingerprint below before proceeding, or "
                           "regenerate the certificate (every device must pair again) "
                           "and restart Sangam.")
    fragment = f"s={pairing.secret}"
    if fingerprint:
        fragment += f"&fp={fingerprint[:12]}"
    pair_url = f"{base}/pair#{fragment}"
    return {
        "pairing_id": pairing.pairing_id,
        "code": pairing.code,
        "device_name": pairing.device_name,
        "status": pairing.status,
        "expires_at": pairing.expires_at.isoformat(),
        "lan_url": base,
        "lan_ips": ips,
        "pair_url": pair_url,
        "payload": pair_url,  # the QR encodes this URL (was JSON pre-P7-2b)
        "fingerprint": fingerprint,
        "tls": tls_serving(),
        "tls_warning": tls_warning,
    }


@router.get("/devices/pairing")
async def list_pairings(request: Request = None,
                        db: AsyncSession = Depends(get_db),
                        user=Depends(get_current_user)):
    await _hydrate_pairings_for_user(db, user.id)
    out = []
    for pairing in sorted(PAIRINGS.values(), key=lambda p: p.created_at, reverse=True):
        if pairing.user_id != user.id:
            continue
        pairing.sweep()
        row = pairing.public()
        row["code"] = pairing.code  # host-only endpoint
        out.append(row)
    # FIX50-D: the Devices screen polls this + /devices every
    # 3-15 s; unchanged answers are 304/0 B now (sweep above
    # still runs, so an expiry flips the ETag in the same tick).
    return conditional_json(request, {"pairings": out})


@router.get("/devices/pairing/{pairing_id}")
async def pairing_status(pairing_id: str, db: AsyncSession = Depends(get_db),
                         user=Depends(get_current_user)):
    return (await _get_pairing(db, pairing_id, user.id)).public()


@router.post("/devices/pairing/{pairing_id}/approve")
async def approve_pairing(pairing_id: str, db: AsyncSession = Depends(get_db),
                          user=Depends(get_current_user)):
    pairing = await _get_pairing(db, pairing_id, user.id)
    if pairing.status != "requested":
        # Approval binds to the requesting device: from pending there
        # is nobody to approve yet (the old approve-then-race window).
        # P51B117-D: each state gets its own plain next step; the
        # old "(status: expired). The phone must present the QR/code
        # first" sent the owner to re-present a dead code.
        detail = {
            "pending": "The phone has not scanned the QR or typed the code yet, so there is nobody to approve. Keep this page open and approve when the phone appears here.",
            "approved": "This pairing is already approved — the phone is signing in. If it does not finish, show a fresh QR code.",
            "denied": "This pairing was denied. Show a fresh QR code to try again.",
            "claimed": "This phone is already linked. It is listed under Paired devices; revoke it there if it should not have access.",
            "expired": "This code expired (codes last 5 minutes), so it cannot be approved. Show a fresh QR code and scan that one.",
        }.get(pairing.status,
              "This pairing cannot be approved now. Show a fresh QR code and scan that one.")
        raise HTTPException(status_code=409, detail=detail)
    pairing.status = "approved"
    await _persist_pairing(db, pairing)
    return pairing.public()


@router.post("/devices/pairing/{pairing_id}/deny")
async def deny_pairing(pairing_id: str, db: AsyncSession = Depends(get_db),
                       user=Depends(get_current_user)):
    pairing = await _get_pairing(db, pairing_id, user.id)
    if pairing.status not in ("pending", "requested"):
        detail = {
            "approved": "This pairing is already approved, so it cannot be denied now. If the phone should not have access, revoke it under Paired devices once it appears there.",
            "denied": "This pairing was already denied. Show a fresh QR code to try again.",
            "claimed": "This phone is already linked, so the pairing cannot be denied. Revoke it under Paired devices to remove its access.",
            "expired": "This code already expired (codes last 5 minutes), so there is nothing to deny. Show a fresh QR code if you still want to link a phone.",
        }.get(pairing.status,
              "This pairing cannot be denied now. Show a fresh QR code if you still want to link a phone.")
        raise HTTPException(status_code=409, detail=detail)
    pairing.status = "denied"
    await _persist_pairing(db, pairing)
    return pairing.public()


# ---------------------------------------------------------------------------
# Request + claim (public — the secret/code is the credential)
# ---------------------------------------------------------------------------

@public_router.post("/devices/pairing/request")
async def request_pairing(payload: PairingPresentIn, request: Request,
                          db: AsyncSession = Depends(get_db)):
    pairing = await _present_or_fail(payload, request, db)
    if pairing.status == "denied":
        raise HTTPException(status_code=403, detail="pairing_denied")
    if pairing.status not in _LIVE:
        raise HTTPException(status_code=404, detail=_GENERIC_FAILURE)
    _mark_requested(pairing, payload, request)
    await _persist_pairing(db, pairing)
    # P51B117-D: the phone waiting screen can now count down to
    # the real expiry instead of implying a fresh 5 minutes.
    return {"pairing_id": pairing.pairing_id, "status": pairing.status,
            "expires_at": pairing.expires_at.isoformat(),
            "expires_in_seconds": _expires_in_seconds(pairing)}


@public_router.post("/devices/pairing/claim")
async def claim_pairing(payload: PairingPresentIn, request: Request,
                        response: Response, db: AsyncSession = Depends(get_db)):
    # Generous poll bucket (separate from failure budget): waiting
    # polls can never lock the phone out.
    store = await get_rate_limit_store()
    poll_key = f"device_claim_poll:{payload.pairing_id or _client_ip(request)}"
    allowed, _ = await store.check_limit(poll_key, POLL_LIMIT, POLL_WINDOW_S)
    if not allowed:
        raise HTTPException(status_code=429, detail="Polling too fast. Try again in a minute.")
    pairing = await _present_or_fail(payload, request, db)
    if pairing.status == "denied":
        raise HTTPException(status_code=403, detail="pairing_denied")
    if pairing.status in ("pending", "requested"):
        _mark_requested(pairing, payload, request)
        await _persist_pairing(db, pairing)
        return JSONResponse(status_code=202,
                            content={"status": "waiting",
                                     "pairing_id": pairing.pairing_id,
                                     "expires_at": pairing.expires_at.isoformat(),
                                     "expires_in_seconds":
                                         _expires_in_seconds(pairing)})
    if pairing.status != "approved":
        if pairing.status == "expired":
            await _persist_pairing(db, pairing)
        raise HTTPException(status_code=404, detail=_GENERIC_FAILURE)
    # Approved + unclaimed + unexpired: consume exactly once. The raw
    # token goes only into an HttpOnly cookie — never the JSON body —
    # plus the CSRF double-submit cookie cookie-auth requires.
    # FIX11-SEC: consumption is a conditional UPDATE, not a status
    # write from the in-memory object. Two concurrent claims that
    # each hydrated their own Pairing from the DB row (secret/code
    # presentation after a restart, before either landed in the
    # PAIRINGS cache) both read "approved" and both minted a
    # device token — exactly-once held only for the shared-object
    # path. The row arbitrates now: one claim transitions
    # approved -> claimed, the other gets rowcount 0 and the
    # generic failure, and no second token is minted.
    now_claim = datetime.now(UTC)
    consumed = await db.execute(
        update(PendingPairing)
        .where(PendingPairing.pairing_id == pairing.pairing_id,
               PendingPairing.status == "approved",
               PendingPairing.expires_at > now_claim)
        .values(status="claimed"))
    await db.commit()
    if not consumed.rowcount:
        pairing.status = "claimed"
        raise HTTPException(status_code=404, detail=_GENERIC_FAILURE)
    pairing.status = "claimed"
    token = _issue_token()
    now = datetime.now(UTC)
    device = PairedDevice(
        id=f"dev-{secrets.token_hex(8)}",
        user_id=pairing.user_id,
        device_name=pairing.device_name,
        token_hash=_hash_token(token),
        created_at=now,
        expires_at=now + DEVICE_TOKEN_TTL,
        last_used_at=None,
        revoked_at=None,
    )
    db.add(device)
    await db.commit()
    await store.reset_limit(f"device_claim_fail:{_client_ip(request)}")
    max_age = int(DEVICE_TOKEN_TTL.total_seconds())
    secure = tls_serving() or request.url.scheme == "https"
    # FIX6-SEC: SameSite=Strict like the login cookie (auth.py).
    response.set_cookie(key=AUTH_COOKIE_NAME, value=token, max_age=max_age,
                        expires=now + DEVICE_TOKEN_TTL, httponly=True,
                        secure=secure, samesite="strict", path="/")
    response.set_cookie(key=CSRF_COOKIE_NAME, value=_issue_csrf_token(),
                        max_age=max_age, expires=now + DEVICE_TOKEN_TTL,
                        httponly=False, secure=secure, samesite="strict", path="/")
    return {
        "auth": "cookie",
        "device_id": device.id,
        "device_name": device.device_name,
        "expires_at": device.expires_at.isoformat(),
    }


# ---------------------------------------------------------------------------
# Paired devices (host)
# ---------------------------------------------------------------------------

def _device_row(device: PairedDevice) -> dict:
    return {
        "id": device.id,
        "device_name": device.device_name,
        "created_at": device.created_at.isoformat() if device.created_at else None,
        "expires_at": device.expires_at.isoformat() if device.expires_at else None,
        "last_used_at": device.last_used_at.isoformat() if device.last_used_at else None,
        "revoked": device.revoked_at is not None,
        "revoked_at": device.revoked_at.isoformat() if device.revoked_at else None,
    }


@router.get("/devices")
async def list_devices(request: Request = None,
                       db: AsyncSession = Depends(get_db),
                       user=Depends(get_current_user)):
    # FIX50-D: light columns (the token hash was hauled for
    # every device on every 3-15 s poll) + conditional answer.
    result = await db.execute(
        select(PairedDevice.id, PairedDevice.device_name,
               PairedDevice.created_at, PairedDevice.expires_at,
               PairedDevice.last_used_at, PairedDevice.revoked_at)
        .where(PairedDevice.user_id == user.id)
        .order_by(PairedDevice.created_at.desc())
        .limit(500))  # P31-PERF: bounded list
    return conditional_json(
        request, {"devices": [_device_row(d) for d in result.all()]})


@router.delete("/devices/{device_id}")
async def revoke_device(device_id: str, db: AsyncSession = Depends(get_db),
                        user=Depends(get_current_user)):
    device = await db.get(PairedDevice, device_id)
    if device is None or device.user_id != user.id:
        raise HTTPException(status_code=404, detail="Device not found")
    if device.revoked_at is None:
        device.revoked_at = datetime.now(UTC)
        await db.commit()
    return {"ok": True, "device_id": device.id, "revoked": True}


@router.post("/devices/revoke-all")
async def revoke_all_devices(db: AsyncSession = Depends(get_db),
                             user=Depends(get_current_user)):
    result = await db.execute(select(PairedDevice).where(
        PairedDevice.user_id == user.id, PairedDevice.revoked_at.is_(None)))
    devices = result.scalars().all()
    now = datetime.now(UTC)
    for device in devices:
        device.revoked_at = now
    await db.commit()
    return {"ok": True, "revoked": len(devices)}


# ---------------------------------------------------------------------------
# mDNS discovery
# ---------------------------------------------------------------------------

@router.get("/devices/discovery")
async def mdns_discovery(request: Request, db: AsyncSession = Depends(get_db),
                         user=Depends(get_current_user)):
    from ..mdns import mdns_status, start_mdns, stop_mdns

    if not await _lan_enabled(db, user.id):
        stop_mdns()
        raise HTTPException(status_code=403,
                            detail="LAN mode is off. Turn it on in Settings → Devices first.")
    port = request.url.port or 8001
    ips = lan_ipv4_addresses()
    start_mdns(port, enabled=True, ips=ips)
    return {
        **mdns_status(),
        "lan_ips": ips,
        "port": port,
        "hostname": "sangam.local",
        "fallback": "QR re-scan in Settings → Devices remains the fallback "
                    "if no peers appear here.",
    }


# ---------------------------------------------------------------------------
# LAN info + certificate (host)
# ---------------------------------------------------------------------------

@router.get("/devices/lan")
async def lan_info(request: Request, db: AsyncSession = Depends(get_db),
                   user=Depends(get_current_user)):
    host_header = (request.headers.get("host") or "").split(":")[0].lower()
    lan_on, require_tls = await _lan_flags(db, user.id)
    # Self-heal the launcher marker so the next normal start binds
    # Wi-Fi when LAN mode is on (P23-LINK-DEVICE).
    sync_lan_marker(lan_on)
    bound = bound_host()
    ips = lan_ipv4_addresses()
    problem = _lan_problem(require_tls, ips) if lan_on else None
    # Honest states for the Devices UI (P7-2b D2, widened P23-LINK):
    # a known problem names itself; an unknown bind (direct uvicorn)
    # is "unknown", never guessed as loopback or reachable.
    if not lan_on:
        state = "off"
    elif problem:
        state = problem
    elif bound == "0.0.0.0":
        state = "reachable"
    else:
        state = "unknown"
    return {
        "ips": ips,
        "port": request.url.port or 8001,
        "loaded_via_loopback": host_header in ("localhost", "127.0.0.1", "::1", ""),
        "host_header": host_header,
        "lan_enabled": lan_on,
        "require_tls": require_tls,
        "bound_host": bound,
        "tls": tls_serving(),
        "desktop": desktop_app(),
        "state": state,
        "problem": problem,
        "reachable": True if state == "reachable" else
                     False if state in ("off", "loopback_only",
                                        "no_lan_address", "virtual_only",
                                        "tls_required_not_serving") else None,
        "pair_url_base": _pair_url_base(request, ips),
        "mdns_hostname": "sangam.local",
    }


@router.get("/devices/cert")
async def get_cert(user=Depends(get_current_user)):
    return cert_info()


@router.post("/devices/cert/regenerate")
async def regenerate_cert(db: AsyncSession = Depends(get_db),
                          user=Depends(get_current_user)):
    had_cert = cert_info().get("state") != "missing"
    try:
        # FIX15-SPEED: RSA-2048 keygen + cert write off-loop
        # (measured 57-591 ms of pure CPU on this VM).
        info = await asyncio.to_thread(generate_cert)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=redact_error_message(str(exc))) from exc
    result = await db.execute(select(PairedDevice).where(
        PairedDevice.user_id == user.id, PairedDevice.revoked_at.is_(None)))
    devices = result.scalars().all()
    now = datetime.now(UTC)
    for device in devices:
        device.revoked_at = now
    await db.commit()
    live_ids = {pid for pid, p in PAIRINGS.items()
                if p.user_id == user.id and p.status in _LIVE}
    pairings_expired = expire_all_pairings()
    result = await db.execute(select(PendingPairing).where(
        PendingPairing.user_id == user.id,
        PendingPairing.status.in_(list(_LIVE))))
    for row in result.scalars().all():
        row.status = "expired"
        if row.pairing_id not in live_ids:
            pairings_expired += 1
    await db.commit()
    return {
        **info,
        "devices_revoked": len(devices),
        "pairings_expired": pairings_expired,
        "warning": (
            ("Regenerating the certificate invalidated all pairings: "
             if had_cert else
             "Creating the certificate invalidated all pairings: ")
            + f"{len(devices)} device(s) revoked and {pairings_expired} pending pairing(s) expired. "
            "Every device must pair again. "
            + ("The desktop app does not serve encrypted LAN, so this "
               "certificate does not encrypt pairing from the app."
               if desktop_app() else
               "Restart with python start.py --lan "
               "(TLS is served automatically when a certificate exists; --no-tls overrides).")
        ),
    }
