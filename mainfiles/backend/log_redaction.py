"""log_redaction.py — redact secrets + machine-pattern PII at the logging boundary.

Decision D-S2 (SG-0543/SG-0582/SG-0365/SG-0148): instead of editing ~170
``logger.*`` call sites, every log record passes through one filter that
redacts secret shapes and machine-pattern PII from the rendered message
before any handler sees it. Install once at startup (``main.py`` lifespan)
and in tests via :func:`install_redacting_filter`.

Scope/limits, recorded honestly:
- The filter redacts ``record.msg`` / ``record.args`` (the formatted
  message). Formatted exception tracebacks are produced after filtering,
  so a traceback frame could in principle still carry a secret-bearing
  local; the boundary that matters there is ``normalize_error``, which
  redacts the exception message before it becomes an event or a response.
- PII redaction covers machine-pattern PII only (e-mail, phone, SSN-like,
  card-like, IPv4 — decision D-S3). Free-form personal names are not
  pattern-matchable and are not claimed redacted.
- Only values that look like secrets are redacted; ordinary text
  (including short tokens, model ids, file ids) passes through unchanged.
"""
from __future__ import annotations

import logging

from .response_events import redact_secrets_and_pii

_INSTALLED = False


def _redact_value(value):
    if isinstance(value, str):
        return redact_secrets_and_pii(value)
    if isinstance(value, tuple):
        return tuple(_redact_value(v) for v in value)
    if isinstance(value, list):
        return [_redact_value(v) for v in value]
    if isinstance(value, dict):
        return {k: _redact_value(v) for k, v in value.items()}
    return value


class RedactingFilter(logging.Filter):
    """stdlib logging filter: redact secrets + PII from the log record."""

    def filter(self, record: logging.LogRecord) -> bool:  # noqa: A003
        try:
            if isinstance(record.msg, str):
                record.msg = redact_secrets_and_pii(record.msg)
            if record.args:
                record.args = _redact_value(record.args)
        except Exception:  # noqa: BLE001 — redaction must never break logging
            pass
        return True


def install_redacting_filter() -> None:
    """Attach the redacting filter to the root stdlib logger (once).

    P14-STRESS: uvicorn's loggers do not propagate to root
    (``propagate: False`` in its logging config), so its access log
    — which records the full request line, query string included —
    bypassed redaction entirely (webhook/download ``?token=`` and
    share-link paths landed in the terminal/log verbatim). Attach
    to those loggers explicitly; the app is imported after uvicorn
    configures logging, so the filter survives on the logger.
    """
    global _INSTALLED
    if _INSTALLED:
        return
    for name in (None, "uvicorn", "uvicorn.access", "uvicorn.error"):
        logger = logging.getLogger(name)
        if not any(isinstance(f, RedactingFilter) for f in logger.filters):
            logger.addFilter(RedactingFilter())
    _INSTALLED = True


def redact_loguru_record(record: dict) -> None:
    """Loguru patcher: redact the formatted message in-place.

    Pass as ``logger.configure(patcher=redact_loguru_record)`` or to
    ``logger.add(..., patcher=...)``. Mutating ``record["message"]`` is
    the documented loguru patcher contract.
    """
    try:
        message = record.get("message")
        if isinstance(message, str):
            record["message"] = redact_secrets_and_pii(message)
    except Exception:  # noqa: BLE001 — redaction must never break logging
        pass
