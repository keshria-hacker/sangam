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


from .database import AsyncSessionLocal
from .http_client import async_client, capped_response_text

# P40-PERF: tables live in the light automation_integration_models module (startup
# registration must not compile this module); re-exported
# identical so existing importers are unchanged.
from .automation_integration_models import (  # noqa: F401,E402
    AutomationIntegration,
    IntegrationPostAttempt,
)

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
# FIX21-SEC: the old [\w.-]+/[\w.-]+ shape accepted "../.." — the
# fixed-host URL repos/{target}/issues then normalised out of
# /repos/ entirely, POSTing with the stored token to another
# GitHub API path. Owner follows GitHub's own rule (no dots);
# repo may be ".github" but never "." or "..".
_GITHUB_TARGET_RE = re.compile(
    r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})/(?![.]{1,2}$)[A-Za-z0-9._-]{1,100}$")


# ---------------------------------------------------------------------------
# Tables (Base.metadata.create_all — the run_guardrails.py precedent)
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# Validation + payload
# ---------------------------------------------------------------------------

def normalize_integration_type(integration_type: str) -> str:
    """Canonical type for a plain-word kind (P51B117-F).

    The page sends ``slack`` / ``github`` / ``webhook_out``; an
    agent or a person typing the words the page shows ("Slack",
    "webhook", "webhook out") gets the same connection instead
    of a refusal echoing what they typed.
    """
    kind = str(integration_type or "").strip().lower()
    kind = kind.replace("-", "_").replace(" ", "_")
    if kind in ("webhook", "webhookout"):
        kind = "webhook_out"
    return kind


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
    integration_type = normalize_integration_type(integration_type)
    if integration_type not in INTEGRATION_TYPES:
        return ("Choose where results should be posted: Slack, "
                "GitHub, or a webhook address of your own.")
    target = (target or "").strip()
    if integration_type == "slack":
        if secret is None and not secret_required:
            pass
        elif not secret:
            return ("Paste the Slack webhook address Slack gave "
                    "you. It is kept private and never shown again.")
        elif not secret.strip().startswith("https://hooks.slack.com/"):
            return ("That is not a Slack webhook address. Paste "
                    "the address Slack gave you, starting with "
                    "https://hooks.slack.com/.")
    elif integration_type == "github":
        if not _GITHUB_TARGET_RE.match(target):
            return ("Write the GitHub project as owner/name, "
                    "like acme/sangam.")
        if secret is None and not secret_required:
            pass
        elif not (secret or "").strip():
            return ("Paste your GitHub token. It is kept private "
                    "and never shown again.")
    elif integration_type == "webhook_out":
        if not (target.startswith("http://")
                or target.startswith("https://")):
            return ("Write the full web address results should "
                    "be posted to, starting with http:// or "
                    "https://.")
    if trigger_id is not None and not str(trigger_id).strip():
        return ("Choose a trigger from the list, or leave it "
                "empty so every triggered run posts here.")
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


def _plain_post_error(exc: BaseException) -> str:
    """Plain words for a failed post (P51B117-F).

    Sangam's own plain refusal above passes through; anything
    else (a transport error naming the address, a library
    traceback) becomes one plain sentence, so the attempt
    history and the Test answer never carry raw internals or
    echo the saved address/token back.
    """
    text = str(exc).strip()
    if (isinstance(exc, RuntimeError) and text
            and "\n" not in text and len(text) <= 500
            and "http" not in text.lower()):
        return text
    return ("The result could not be posted. Check the "
            "connection and that the other service is "
            "reachable, then try again.")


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
            timeout=POST_TIMEOUT_SECONDS) as client, client.stream(
            "POST", url, json=json_body,
            headers=headers or {}) as response:
        return (response.status_code,
                await capped_response_text(response))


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
            raise RuntimeError(
                "This Slack connection has no webhook address "
                "saved, so nothing was posted. Edit the "
                "connection and paste the address Slack gave you.")
        # The Slack text is a one-liner built from the bounded payload
        # — no message text ever travels to Slack.
        text = (f"Sangam run {payload.get('run_id') or 'test'} "
                f"finished: {payload.get('status')}.")
        return await post(secret, {"text": text},
                          {"Content-Type": "application/json"})
    if integration.type == "github":
        if not secret:
            raise RuntimeError(
                "This GitHub connection has no token saved, so "
                "nothing was posted. Edit the connection and "
                "paste your GitHub token.")
        owner_repo = (integration.target or "").strip()
        if not _GITHUB_TARGET_RE.match(owner_repo):
            raise RuntimeError(
                "This GitHub connection does not name a project "
                "as owner/name, so nothing was posted. Edit the "
                "connection and write it like acme/sangam.")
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
                    "reason": "This run was already posted here, "
                              "so it was not posted again."}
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
            error = ("The other service refused the post (it "
                     f"answered {http_status}). Check the "
                     "connection, then try again.")
        except Exception as exc:  # noqa: BLE001 — retry, then record
            error = _plain_post_error(exc)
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
