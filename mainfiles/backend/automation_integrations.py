"""automation_integrations.py — P3-29: automation integrations registry.

Idea-level adaptation (no code copied, no names/branding in Sangam):
* #4 OpenHands/OpenHands (MIT) — automations that integrate with
  Slack, GitHub, Linear and more, running on a schedule or in
  response to webhook events; e.g. reports that publish to Slack.

P3-3 built the trigger layer (``RunTrigger``, cron/webhook/API
fires, the Automations tab). What it did NOT build — the gap this
module closes — is the integrations registry: per-account
integration records (Slack / GitHub / webhook-out) so a run created
from a trigger records its trigger and posts results back.

Secrets reuse the established ProviderKey pattern
(``security.encrypt_field`` / ``decrypt_field``, Fernet): the secret
lives only in ``secret_encrypted`` (LargeBinary), never in a
plaintext column, never in an API response, never in a log line or
a stored error string (error text is sanitised — URLs stripped —
because a Slack webhook URL *is* its credential).

Payload (D-P329-5): exactly ``source`` / ``event`` / ``run_id`` /
``trigger_id`` / ``status`` / ``tokens`` / ``cost_usd`` /
``finished_at``. No run title (trigger titles embed task text), no
steps, no error text, no message text, no secrets.

Posting never fails the run (D-P329-7): at most 3 attempts, 5 s
timeout each, then one ``IntegrationPostAttempt`` row with status
``failed``. One attempt row per (integration, run); a second fire
for the same run never re-posts.
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import logging
import re
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import LargeBinary, Text
from sqlalchemy.orm import Mapped, mapped_column

from .database import AsyncSessionLocal, Base
from .http_client import async_client  # P9-PERF: shared SSL context
from .security import decrypt_field, encrypt_field

logger = logging.getLogger("sangam.automation_integrations")

INTEGRATION_TYPES = ("slack", "github", "webhook_out")
POST_STATUSES = ("posted", "failed")
MAX_ATTEMPTS = 3
POST_TIMEOUT_SECONDS = 5.0
MAX_ERROR_CHARS = 500

# A URL in an error string is a leak vector: a Slack webhook URL is
# its credential, and httpx errors embed the request URL. Strip any
# URL from anything stored or logged about a post attempt.
_URL_RE = re.compile(r"https?://\S+")
_GITHUB_TARGET_RE = re.compile(r"^[\w.\-]+/[\w.\-]+$")


# ---------------------------------------------------------------------------
# Tables (Base.metadata.create_all — the run_guardrails.py precedent)
# ---------------------------------------------------------------------------

class AutomationIntegration(Base):
    """One result-posting integration owned by one account.

    ``type`` is slack | github | webhook_out. ``target`` is the
    non-secret destination: a display label for Slack (e.g.
    ``#reports``), ``owner/repo`` for GitHub, an http(s) URL for
    webhook-out. ``secret_encrypted`` holds the credential (Slack
    webhook URL / GitHub PAT / optional webhook-out HMAC key),
    encrypted with the ProviderKey Fernet pattern — never plaintext.
    ``trigger_id`` NULL means "every triggered run for this account";
    set means only runs from that trigger. ``enabled`` defaults True
    (creation with a secret is explicit consent to post).
    """

    __tablename__ = "automation_integrations"

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    user_id: Mapped[str] = mapped_column(Text, index=True)
    type: Mapped[str] = mapped_column(Text)  # slack | github | webhook_out
    name: Mapped[str] = mapped_column(Text)
    target: Mapped[str] = mapped_column(Text, default="")
    secret_encrypted: Mapped[bytes | None] = mapped_column(
        LargeBinary, nullable=True)
    trigger_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    enabled: Mapped[bool] = mapped_column(default=True)
    created_at: Mapped[datetime] = mapped_column(
        default=lambda: datetime.now(UTC))
    updated_at: Mapped[datetime] = mapped_column(
        default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC))

    @property
    def secret_set(self) -> bool:
        return bool(self.secret_encrypted)

    def set_secret(self, secret: str | None) -> None:
        """Store a secret encrypted (empty/None clears it)."""
        self.secret_encrypted = (
            encrypt_field(secret) if secret else None)

    def get_secret(self) -> str:
        """Decrypt the stored secret (empty when none is set).

        Raises EncryptionError when the stored bytes cannot be
        decrypted — the caller treats that as a failed post, never
        logs the value.
        """
        if not self.secret_encrypted:
            return ""
        return decrypt_field(self.secret_encrypted)


class IntegrationPostAttempt(Base):
    """One post attempt set for (integration, run).

    ``run_id`` NULL marks a Test post (no run). ``run_status`` is the
    run's terminal status (``done`` | ``error``) for run posts.
    ``error`` is sanitised (URLs stripped, 500 chars) — it must never
    carry a secret. ``attempts`` counts the tries inside this row's
    single bounded retry loop.
    """

    __tablename__ = "integration_post_attempts"

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    integration_id: Mapped[str] = mapped_column(Text, index=True)
    user_id: Mapped[str] = mapped_column(Text, index=True)
    run_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    trigger_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    run_status: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(Text, default="failed")
    attempts: Mapped[int] = mapped_column(default=0)
    http_status: Mapped[int | None] = mapped_column(nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        default=lambda: datetime.now(UTC))
    completed_at: Mapped[datetime | None] = mapped_column(nullable=True)


# ---------------------------------------------------------------------------
# Validation + payload
# ---------------------------------------------------------------------------

def validate_integration(integration_type: str, target: str,
                         secret: str | None,
                         trigger_id: str | None = None,
                         *, secret_required: bool = True) -> str | None:
    """Return an error message or None when the definition is valid.

    ``secret`` None means "not supplied": on create that is an error
    for slack/github (``secret_required`` True); on update it means
    "keep the stored secret" (``secret_required`` False) and the
    secret checks are skipped.
    """
    if integration_type not in INTEGRATION_TYPES:
        return (f"Invalid integration type: {integration_type}. Use: "
                f"{', '.join(INTEGRATION_TYPES)}.")
    target = (target or "").strip()
    if integration_type == "slack":
        if secret is None and not secret_required:
            pass
        elif not secret:
            return ("Slack integrations need the incoming-webhook URL "
                    "as the secret (it is the credential).")
        elif not secret.strip().startswith("https://hooks.slack.com/"):
            return ("Slack secret must be an incoming-webhook URL "
                    "(https://hooks.slack.com/...).")
    elif integration_type == "github":
        if not _GITHUB_TARGET_RE.match(target):
            return ("GitHub target must be owner/repo, e.g. acme/sangam.")
        if secret is None and not secret_required:
            pass
        elif not (secret or "").strip():
            return ("GitHub integrations need a personal access token "
                    "as the secret.")
    elif integration_type == "webhook_out":
        if not (target.startswith("http://")
                or target.startswith("https://")):
            return "Webhook target must be an http(s) URL."
    if trigger_id is not None and not str(trigger_id).strip():
        return "trigger_id must be a trigger id or omitted."
    return None


def build_result_payload(*, run_id: str | None, trigger_id: str | None,
                         status: str, tokens: int = 0,
                         cost_usd: float = 0.0,
                         event: str = "run_finished") -> dict:
    """The bounded result payload (D-P329-5).

    Fixed keys only; no title, steps, error text, message text, or
    secrets. ``tokens``/``cost_usd`` are 0 when the run kind does not
    record them (automation-target runs have no AgentRun row).
    """
    return {
        "source": "sangam",
        "event": event,
        "run_id": run_id,
        "trigger_id": trigger_id,
        "status": status,
        "tokens": max(0, int(tokens or 0)),
        "cost_usd": max(0.0, float(cost_usd or 0.0)),
        "finished_at": datetime.now(UTC).isoformat(),
    }


def _sanitise_error(text: str | None) -> str | None:
    """Strip URLs (a Slack webhook URL is a credential) and cap length."""
    if not text:
        return None
    return _URL_RE.sub("[redacted-url]", text)[:MAX_ERROR_CHARS] or None


def _sign_hmac(secret: str, body: bytes) -> str:
    return hmac.new(secret.encode("utf-8"), body,
                    hashlib.sha256).hexdigest()


# ---------------------------------------------------------------------------
# HTTP transport (injectable for tests)
# ---------------------------------------------------------------------------

async def _http_post_default(url: str, json_body: dict,
                             headers: dict | None = None) -> tuple[int, str]:
    """POST JSON with a bounded timeout; returns (status, body text).

    Raises on transport failure (the caller converts that into a
    failed attempt). The URL is never logged here — for Slack it is
    the credential.
    """

    async with async_client(
            timeout=POST_TIMEOUT_SECONDS) as client:
        response = await client.post(
            url, json=json_body, headers=headers or {})
        return response.status_code, response.text[:2000]


# Module-level transport so tests can stub it without a live server;
# the probe exercises the real default against a local stub endpoint.
_http_post = _http_post_default


async def _send_to_integration(integration: AutomationIntegration,
                               payload: dict,
                               http_post: Any = None) -> tuple[int, str]:
    """Deliver one payload to one integration. Returns (status, body).

    Raises on transport failure or on a missing/undecryptable secret
    (both become a failed attempt, never a raised post).
    """
    post = http_post or _http_post
    secret = integration.get_secret()
    if integration.type == "slack":
        if not secret:
            raise RuntimeError("Slack integration has no webhook URL set.")
        # The Slack text is a one-liner built from the bounded payload
        # — no message text ever travels to Slack.
        text = (f"Sangam run {payload.get('run_id') or 'test'} "
                f"finished: {payload.get('status')}.")
        return await post(secret, {"text": text},
                          {"Content-Type": "application/json"})
    if integration.type == "github":
        if not secret:
            raise RuntimeError("GitHub integration has no token set.")
        owner_repo = (integration.target or "").strip()
        body = (
            f"Run {payload.get('run_id') or 'test'} finished with "
            f"status {payload.get('status')}.\n"
            f"Trigger: {payload.get('trigger_id') or '—'}\n"
            f"Tokens: {payload.get('tokens', 0)}\n"
            f"Cost: ${float(payload.get('cost_usd') or 0.0):.4f}\n"
            f"Finished: {payload.get('finished_at')}\n")
        return await post(
            f"https://api.github.com/repos/{owner_repo}/issues",
            {"title": (f"Sangam run {payload.get('run_id') or 'test'}: "
                       f"{payload.get('status')}"),
             "body": body},
            {"Accept": "application/vnd.github+json",
             "Authorization": f"Bearer {secret}",
             "Content-Type": "application/json"})
    # webhook_out
    raw = json.dumps(payload, sort_keys=True).encode("utf-8")
    headers = {"Content-Type": "application/json"}
    if secret:
        headers["X-Sangam-Signature"] = _sign_hmac(secret, raw)
    return await post(integration.target, payload, headers)


# ---------------------------------------------------------------------------
# Posting — the result-posting step (D-P329-6 / D-P329-7)
# ---------------------------------------------------------------------------

async def post_run_result(*, run_id: str | None, user_id: str,
                          trigger_id: str | None, status: str,
                          tokens: int = 0, cost_usd: float = 0.0,
                          event: str = "run_finished",
                          http_post: Any = None,
                          max_attempts: int = MAX_ATTEMPTS) -> list[dict]:
    """Post one finished run's result to every matching integration.

    Matching = enabled integrations owned by ``user_id`` whose
    ``trigger_id`` is NULL (all triggered runs) or equals this
    trigger. One attempt row per (integration, run); an existing row
    for the same run is never re-posted (idempotent). Bounded
    retries (``max_attempts``, 5 s timeout each). Never raises: a
    failure is a recorded ``failed`` attempt, and the run's own
    outcome is untouched. Returns one result dict per integration
    considered.
    """
    from sqlalchemy import select

    payload = build_result_payload(
        run_id=run_id, trigger_id=trigger_id, status=status,
        tokens=tokens, cost_usd=cost_usd, event=event)
    results: list[dict] = []
    try:
        async with AsyncSessionLocal() as db:
            rows = (await db.execute(
                select(AutomationIntegration).where(
                    AutomationIntegration.user_id == user_id,
                    AutomationIntegration.enabled.is_(True),
                ).order_by(AutomationIntegration.created_at)
            )).scalars().all()
            integrations = [
                r for r in rows
                if r.trigger_id is None or r.trigger_id == trigger_id]
            for integration in integrations:
                result = await _post_once(
                    db, integration, payload, run_id=run_id,
                    trigger_id=trigger_id, status=status,
                    http_post=http_post, max_attempts=max_attempts)
                results.append(result)
    except Exception:  # noqa: BLE001 — posting never breaks the run
        logger.warning("result posting failed for run %s",
                       run_id, exc_info=True)
    return results


async def _post_once(db: Any, integration: AutomationIntegration,
                     payload: dict, *, run_id: str | None,
                     trigger_id: str | None, status: str,
                     http_post: Any = None,
                     max_attempts: int = MAX_ATTEMPTS) -> dict:
    """Post to one integration with bounded retries; record the attempt."""
    from sqlalchemy import select

    base = {"integration_id": integration.id, "run_id": run_id,
            "trigger_id": trigger_id}
    if run_id is not None:
        existing = (await db.execute(
            select(IntegrationPostAttempt).where(
                IntegrationPostAttempt.integration_id == integration.id,
                IntegrationPostAttempt.run_id == run_id,
            ).limit(1)
        )).scalars().first()
        if existing is not None:
            return {**base, "posted": existing.status == "posted",
                    "skipped": True,
                    "reason": "already attempted for this run"}
    attempts = 0
    last_http: int | None = None
    error: str | None = None
    posted = False
    for attempt in range(1, max(1, int(max_attempts)) + 1):
        attempts = attempt
        try:
            http_status, _body = await _send_to_integration(
                integration, payload, http_post=http_post)
            last_http = http_status
            if 200 <= http_status < 300:
                posted = True
                error = None
                break
            error = f"HTTP {http_status}"
        except Exception as exc:  # noqa: BLE001 — retry, then record
            error = _sanitise_error(f"{type(exc).__name__}: {exc}")
            last_http = None
        if attempt < max_attempts:
            await asyncio.sleep(0.2 * (2 ** (attempt - 1)))
    try:
        db.add(IntegrationPostAttempt(
            id=f"att-{uuid.uuid4().hex[:12]}",
            integration_id=integration.id, user_id=integration.user_id,
            run_id=run_id, trigger_id=trigger_id, run_status=status,
            status="posted" if posted else "failed",
            attempts=attempts, http_status=last_http, error=error,
            completed_at=datetime.now(UTC)))
        await db.commit()
    except Exception:  # noqa: BLE001 — the attempt record never breaks posting
        logger.warning("could not record post attempt for %s",
                       integration.id, exc_info=True)
        try:
            await db.rollback()
        except Exception:  # noqa: BLE001
            pass
    return {**base, "posted": posted, "attempts": attempts,
            "http_status": last_http,
            **({"error": error} if error else {})}


async def notify_trigger_run_finished(*, trigger_id: str, user_id: str,
                                      run_id: str,
                                      status: str, tokens: int = 0,
                                      cost_usd: float = 0.0,
                                      http_post: Any = None) -> list[dict]:
    """Hook called when a trigger-created run finishes (D-P329-6).

    Takes plain ``trigger_id`` / ``user_id`` scalars, never the ORM
    row: by the time the hook runs, the target's session work
    (rollback + commit) may have expired the row, and reading an
    attribute off it would raise MissingGreenlet. Best-effort and
    non-raising by construction — ``post_run_result`` already
    swallows its own failures, and this wrapper swallows the rest
    so a posting problem can never fail the run it reports on.
    """
    try:
        return await post_run_result(
            run_id=run_id, user_id=user_id,
            trigger_id=trigger_id, status=status,
            tokens=tokens, cost_usd=cost_usd, http_post=http_post)
    except Exception:  # noqa: BLE001 — the hook never breaks the run
        logger.warning("trigger-run notification failed for %s",
                       run_id, exc_info=True)
        return []
