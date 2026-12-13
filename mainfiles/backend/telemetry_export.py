"""telemetry_export.py — P8-GAP-2 opt-in OTEL / Langfuse export.

Default OFF. The owner configures one endpoint + secret (Fernet-
encrypted, never returned/logged) and presses Export: egress-ledger
*metadata* (kind, destination label, host, locality, byte estimate,
timestamp — never prompt/message content) is sent as OTLP/HTTP JSON
traces or a Langfuse ingestion batch (shapes only, ideas-only credit).
Manual trigger only; every export is itself recorded in the egress
ledger by the route. SSRF guard on the endpoint (https, public host;
http only for localhost collectors).
"""
from __future__ import annotations

import base64
import hashlib
import uuid
from datetime import UTC, datetime
from urllib.parse import urlparse

from sqlalchemy import Boolean, DateTime, LargeBinary, String, Text, select
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base
from .security import decrypt_field

KINDS = ("otlp", "langfuse")
MAX_EVENTS = 500


class TelemetryError(ValueError):
    pass


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


class TelemetryConfig(Base):
    __tablename__ = "telemetry_configs"

    user_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    kind: Mapped[str] = mapped_column(String(16), default="otlp")
    endpoint: Mapped[str] = mapped_column(String(500), default="")
    secret_encrypted: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    last_exported_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now, onupdate=_now)

    def secret(self) -> str:
        return decrypt_field(self.secret_encrypted) if self.secret_encrypted else ""


def validate_endpoint(url: str) -> str:
    url = (url or "").strip()
    parsed = urlparse(url)
    if parsed.username or parsed.password:
        raise TelemetryError("Put credentials in the secret field, not the URL.")
    if parsed.scheme == "http" and parsed.hostname in ("localhost", "127.0.0.1", "::1"):
        return url
    if parsed.scheme != "https" or not parsed.hostname:
        raise TelemetryError("Endpoint must be https:// (http only for a localhost collector).")
    from .ingest_url import IngestUrlError, validate_url  # noqa: PLC0415
    try:
        validate_url(url)
    except IngestUrlError as exc:
        raise TelemetryError(str(exc)) from None
    return url


def config_out(cfg: TelemetryConfig | None) -> dict:
    if cfg is None:
        return {"kind": "otlp", "endpoint": "", "enabled": False,
                "secret_set": False, "last_exported_at": None,
                "last_error": None}
    return {"kind": cfg.kind, "endpoint": cfg.endpoint,
            "enabled": bool(cfg.enabled),
            "secret_set": bool(cfg.secret_encrypted),
            "last_exported_at": cfg.last_exported_at.isoformat() + "Z"
            if cfg.last_exported_at else None,
            "last_error": cfg.last_error}


def _attrs(event: dict) -> list[dict]:
    pairs = [("sangam.run_kind", event["run_kind"]),
             ("sangam.destination", event["destination_label"]),
             ("sangam.host", event["host"]),
             ("sangam.locality", event["locality"])]
    return [{"key": k, "value": {"stringValue": str(v)}} for k, v in pairs] + [
        {"key": "sangam.bytes_approx",
         "value": {"intValue": str(int(event["bytes_approx"] or 0))}}]


def otlp_payload(events: list[dict]) -> dict:
    spans = []
    for e in events:
        trace = hashlib.sha256(e["id"].encode()).hexdigest()[:32]
        start_ns = int(e["created_at"].timestamp() * 1e9)
        spans.append({"traceId": trace, "spanId": trace[:16],
                      "name": f"sangam.egress.{e['run_kind']}",
                      "kind": 3, "startTimeUnixNano": str(start_ns),
                      "endTimeUnixNano": str(start_ns),
                      "attributes": _attrs(e)})
    return {"resourceSpans": [{
        "resource": {"attributes": [{"key": "service.name",
                                     "value": {"stringValue": "sangam"}}]},
        "scopeSpans": [{"scope": {"name": "sangam.egress"},
                        "spans": spans}]}]}


def langfuse_payload(events: list[dict]) -> dict:
    batch = []
    for e in events:
        ts = e["created_at"].astimezone(UTC).isoformat()
        batch.append({"id": uuid.uuid4().hex, "type": "trace-create",
                      "timestamp": ts,
                      "body": {"id": e["id"], "name": f"sangam.egress.{e['run_kind']}",
                               "timestamp": ts,
                               "metadata": {"destination": e["destination_label"],
                                            "host": e["host"],
                                            "locality": e["locality"],
                                            "bytes_approx": e["bytes_approx"]}}})
    return {"batch": batch}


async def export_now(db, cfg: TelemetryConfig, *, transport=None) -> dict:
    """Send recent egress metadata. Caller commits. Honest result."""
    if not cfg.enabled:
        raise TelemetryError("Export is off. Turn it on first — nothing was sent.")
    if not cfg.endpoint:
        raise TelemetryError("Set an endpoint first — nothing was sent.")
    from .ledgers import EgressEvent  # noqa: PLC0415
    rows = (await db.execute(select(EgressEvent).where(
        EgressEvent.user_id == cfg.user_id).order_by(
        EgressEvent.created_at.desc()).limit(MAX_EVENTS))).scalars().all()
    events = [{"id": r.id, "run_kind": r.run_kind,
               "destination_label": r.destination_label, "host": r.host,
               "locality": r.locality, "bytes_approx": r.bytes_approx,
               "created_at": (r.created_at if r.created_at.tzinfo
                              else r.created_at.replace(tzinfo=UTC))}
              for r in rows if r.created_at]
    payload = (langfuse_payload(events) if cfg.kind == "langfuse"
               else otlp_payload(events))
    headers = {"Content-Type": "application/json"}
    secret = cfg.secret()
    if secret:
        if cfg.kind == "langfuse" and ":" in secret:
            headers["Authorization"] = "Basic " + base64.b64encode(
                secret.encode()).decode()
        else:
            headers["Authorization"] = f"Bearer {secret}"
    try:
        if transport is not None:
            # Test seam only; production pins (below).
            from .http_client import async_client  # noqa: PLC0415

            async with async_client(timeout=30.0, follow_redirects=False,
                                    transport=transport) as client:
                resp = await client.post(cfg.endpoint, json=payload,
                                         headers=headers)
        else:
            # P15-STRESS: re-validate + pin at use time — the endpoint
            # was only checked when saved, and DNS may have moved.
            from .ingest_url import pinned_request, resolve_configured_url  # noqa: PLC0415

            resp = await pinned_request(
                resolve_configured_url(cfg.endpoint), "POST",
                json=payload, headers=headers, timeout=30.0,
                max_bytes=1_000_000)
        if resp.status_code not in (200, 201, 202, 207):
            raise TelemetryError(
                f"Collector answered HTTP {resp.status_code}; nothing recorded as sent.")
    except TelemetryError as exc:
        cfg.last_error = str(exc)
        await db.flush()
        return {"ok": False, "error": str(exc), "events": 0}
    except Exception as exc:  # noqa: BLE001 — honest, secret-free
        cfg.last_error = f"Export failed: {exc.__class__.__name__}"
        await db.flush()
        return {"ok": False, "error": cfg.last_error, "events": 0}
    cfg.last_exported_at = _now()
    cfg.last_error = None
    await db.flush()
    return {"ok": True, "events": len(events), "kind": cfg.kind,
            "endpoint_host": urlparse(cfg.endpoint).hostname}
