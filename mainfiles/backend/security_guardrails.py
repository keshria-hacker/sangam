"""
security_guardrails.py — Batch 2 (security) guardrail layer.

Own-systems-only security testing inside Sangam. Every security run
names a target that must already be on the user's allowlist; the scope
check runs BEFORE any tool fires, and again at approval time (the
allowlist may have changed between creation and approval).

MUST-NOT-BUILD (refused by design, documented here so no later batch
quietly adds them):
- unrestricted autonomous exploitation;
- WAF/CAPTCHA bypass tooling;
- DDoS, RAT, phishing, brute-force / credential-stuffing, wireless
  deauth, session-hijack, backdoor / payload-injector tooling
  (see the EXCLUSIONS list in security_catalog.py);
- hunting third-party targets without allowlist proof;
- auto-install-and-run of arbitrary GitHub tools;
- agent-invented credentials (credential entry only from explicit
  user input, and this module never accepts credentials at all);
- purchases / checkouts without separate explicit confirmation
  (no purchase path exists in this module).

Models live here (not models.py) so the batch touches only its own
files; importing api_routes/security_routes.py registers these tables
with Base.metadata. RunStore mirroring uses contracts.run_store when
available; failures to mirror are swallowed — the audit table is the
durable record, RunStore is only the live plane.
"""
from __future__ import annotations

import json
import re
import shutil
import socket
import subprocess
import urllib.request
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import BinaryIO, Callable
from urllib.parse import urlparse

from sqlalchemy import ForeignKey
from .tolerant_types import TolerantString as String  # FIX4-REL
from .tolerant_types import TolerantText as Text  # FIX4-REL
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base
from .jsonutil import dumps_bounded_list, dumps_bounded_value
from .tolerant_types import TolerantDateTime as DateTime  # FIX3-REL

# ---------------------------------------------------------------- models

def _now() -> datetime:
    return datetime.now(UTC)


class SecurityAllowlistTarget(Base):
    """One user-declared in-scope target: exact host or *.domain."""
    __tablename__ = "security_allowlist_targets"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    host_pattern: Mapped[str] = mapped_column(String(255))
    note: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class SecurityRun(Base):
    """A security run: created PENDING, executed only via approve.

    phase walks Recon -> Vuln-hunter -> Validator -> Reporter as plain
    strings on this row (no separate tabs); browser modes each need
    their own approval flag on this row.
    """
    __tablename__ = "security_runs"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    target: Mapped[str] = mapped_column(String(512))
    scope: Mapped[str] = mapped_column(Text, default="")
    tool_class: Mapped[str] = mapped_column(String(64), default="recon")
    status: Mapped[str] = mapped_column(String(32), default="pending")
    phase: Mapped[str] = mapped_column(String(32), default="recon")
    isolation: Mapped[str] = mapped_column(String(32), default="")
    isolation_warning: Mapped[str] = mapped_column(Text, default="")
    image_used: Mapped[str] = mapped_column(String(255), default="")
    browser_automation_approved: Mapped[bool] = mapped_column(default=False)
    browser_security_approved: Mapped[bool] = mapped_column(default=False)
    # SG-0655 (D-BR-6): True once a browser invocation on this run was
    # cancelled (stop after the current action, partial results kept).
    # The run itself is never "cancelled" (status is unchanged); this
    # column makes the invocation state queryable from the run record
    # without scanning the audit rows.
    browser_cancelled: Mapped[bool] = mapped_column(default=False)
    result_json: Mapped[str] = mapped_column(Text, default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class SecurityFinding(Base):
    """A finding on a run. Severity is a band derived from CVSS."""
    __tablename__ = "security_findings"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    run_id: Mapped[str] = mapped_column(String(32), ForeignKey("security_runs.id"), index=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    title: Mapped[str] = mapped_column(String(512))
    severity: Mapped[str] = mapped_column(String(32), default="unknown")
    cvss_score: Mapped[float | None] = mapped_column(default=None)
    owasp_category: Mapped[str] = mapped_column(String(128), default="")
    status: Mapped[str] = mapped_column(String(32), default="candidate")
    validation_verdict: Mapped[str] = mapped_column(String(32), default="")
    validation_notes: Mapped[str] = mapped_column(Text, default="")
    evidence: Mapped[str] = mapped_column(Text, default="")
    patch_diff: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class SecurityAudit(Base):
    """Durable audit row for every security action."""
    __tablename__ = "security_audit"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    run_id: Mapped[str] = mapped_column(String(32), index=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    action: Mapped[str] = mapped_column(String(128))
    summary: Mapped[str] = mapped_column(Text, default="")
    poc_reference: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class SecurityCatalogSetting(Base):
    """Per-user enable/disable override for one catalog entry."""
    __tablename__ = "security_catalog_settings"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    entry_name: Mapped[str] = mapped_column(String(64), index=True)
    enabled: Mapped[bool] = mapped_column(default=True)


# ------------------------------------------------------------- scope check

def extract_host(target: str) -> str:
    """Host part of a URL or bare hostname, lowercased, port stripped."""
    raw = (target or "").strip()
    if not raw:
        return ""
    parsed = urlparse(raw if "://" in raw else f"https://{raw}")
    host = (parsed.hostname or "").lower()
    return host


def _effective_port(parsed) -> int | None:
    """Effective port of a parsed URL: the explicit port, else the
    scheme default (443 https / 80 http), else None. An invalid
    (out-of-range / non-numeric) explicit port returns -1, which
    matches no pattern."""
    try:
        if parsed.port is not None:
            return parsed.port
    except ValueError:
        return -1
    scheme = (parsed.scheme or "").lower()
    if scheme == "https":
        return 443
    if scheme == "http":
        return 80
    return None


def check_scope(target: str, allowlist: list[str]) -> bool:
    """True iff target's host (and port) matches an allowlist pattern.

    Patterns are exact hosts (``example.com``) or wildcards
    (``*.example.com`` — matches subdomains only, not the apex), each
    optionally pinning a port (``example.com:8443``,
    ``*.example.com:8443``). SG-0652 (D-BR-7): a bare host pattern
    matches only the scheme's default port (443 for https, 80 for
    http); a pinned pattern matches only its port. An empty allowlist
    denies everything: no proof, no run.
    """
    from urllib.parse import urlparse

    raw = (target or "").strip()
    if not raw:
        return False
    parsed = urlparse(raw if "://" in raw else f"https://{raw}")
    host = (parsed.hostname or "").lower()
    if not host:
        return False
    port = _effective_port(parsed)
    scheme = (parsed.scheme or "").lower()
    default_port = 443 if scheme == "https" else 80 if scheme == "http" else None
    for pattern in allowlist:
        pat = (pattern or "").strip().lower()
        if not pat:
            continue
        if ":" in pat and pat.rpartition(":")[2].isdigit():
            host_pat, _, port_s = pat.rpartition(":")
            if port != int(port_s):
                continue
        else:
            # Bare pattern: only the scheme's default port is in scope.
            host_pat = pat
            if port is None or port == -1 or default_port is None \
                    or port != default_port:
                continue
        if host_pat.startswith("*."):
            suffix = host_pat[1:]  # ".example.com"
            if host.endswith(suffix) and host != host_pat[2:]:
                return True
        elif host == host_pat:
            return True
    return False


# ------------------------------------------------------------ CVSS -> band

def severity_from_cvss(score: float | None) -> str:
    """CVSS v3-style band. None/invalid -> 'unknown' (never invented)."""
    if score is None:
        return "unknown"
    try:
        value = float(score)
    except (TypeError, ValueError):
        return "unknown"
    if value <= 0:
        return "none"
    if value < 4.0:
        return "low"
    if value < 7.0:
        return "medium"
    if value < 9.0:
        return "high"
    return "critical"


# ---------------------------------------------------------------- phases

PHASES = ["recon", "vuln-hunter", "validator", "reporter"]
PHASE_LABELS = {
    "recon": "Recon",
    "vuln-hunter": "Vuln-hunter",
    "validator": "Validator",
    "reporter": "Reporter",
}
VALIDATION_VERDICTS = {"PASS", "KILL", "DOWNGRADE", "CHAIN-REQUIRED"}


def next_phase(phase: str) -> str | None:
    """Next engagement phase, or None when already at Reporter."""
    try:
        idx = PHASES.index(phase)
    except ValueError:
        return None
    return PHASES[idx + 1] if idx + 1 < len(PHASES) else None


# ------------------------------------------------------- RunStore mirror

def mirror_runstore(run_id: str, owner_id: str, title: str, state: str) -> None:
    """Best-effort mirror onto contracts.run_store (live plane only).

    The audit table is authoritative; a mirror failure must never fail
    the security operation itself, so every error is swallowed here.
    """
    try:
        from .contracts import RunState, run_store
        record = run_store.get(run_id)
        if record is None:
            record = run_store.create(kind="security", owner_id=owner_id,
                                      title=title, run_id=run_id)
        wanted = RunState(state) if state in RunState._value2member_map_ else None
        if wanted is not None and record.state != wanted:
            # PENDING -> SUCCEEDED is illegal; step through RUNNING.
            if record.state == RunState.PENDING and wanted != RunState.RUNNING:
                record.transition(RunState.RUNNING)
            record.transition(wanted)
    except Exception:
        pass


def _bounded_poc_reference(poc_reference: str) -> str:
    """Cap the audit reference at 2000 chars without corrupting JSON.

    P34-STRESS: poc_reference is written as JSON by the browser
    routes (results list, barrier/judge/replay dicts) and parsed
    back by the barrier/judge endpoints. Slicing the serialised
    string past the cap stored invalid JSON, so a long browser
    run's record silently degraded to the human-summary fallback
    (or "unparseable record") — the P33 sliced-JSON family, one
    layer down in the shared writer. JSON values now shrink via
    dumps_bounded_* (valid JSON, same cap); a non-JSON human
    reference keeps the plain slice it always had."""
    if len(poc_reference) <= 2000:
        return poc_reference
    try:
        parsed = json.loads(poc_reference)
    except (ValueError, TypeError, RecursionError):
        return poc_reference[:2000]
    if isinstance(parsed, list):
        return dumps_bounded_list(parsed, 2000)
    return dumps_bounded_value(parsed, 2000)


def audit_row(run_id: str, user_id: str, action: str, summary: str = "",
              poc_reference: str = "") -> SecurityAudit:
    import uuid
    return SecurityAudit(
        id=f"sa-{uuid.uuid4().hex[:12]}", run_id=run_id, user_id=user_id,
        action=action, summary=summary[:2000],
        poc_reference=_bounded_poc_reference(poc_reference),
    )


# ------------------------------------------------- passive recon (v1, safe)

def _default_fetch_text(url: str, timeout: float = 10.0) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": "Sangam-Security-Recon/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 — allowlisted target only
        return resp.read(65536).decode("utf-8", "replace")


def default_fetch_headers(url: str) -> dict:
    req = urllib.request.Request(url, method="HEAD",
                                 headers={"User-Agent": "Sangam-Security-Recon/1.0"})
    with urllib.request.urlopen(req, timeout=10.0) as resp:  # noqa: S310
        return dict(resp.headers.items())


def default_resolve_dns(host: str) -> list[str]:
    return list({socket.gethostbyname(host)})


# Injectable fetchers: tests replace these; production uses the defaults.
# Keys: "headers", "text", "dns". Each is a callable, never real network
# unless the caller leaves the default in place.
RECON_FETCHERS: dict[str, object] = {
    "headers": default_fetch_headers,
    "text": _default_fetch_text,
    "dns": default_resolve_dns,
}


def run_passive_recon(target: str) -> dict:
    """SAFE, passive-only recon: headers, robots.txt, sitemap, DNS.

    No crawling, no probing, no exploitation. Every fetcher failure is
    recorded as data (``error`` on that section), never raised — a
    failed fetch is a recon result, not a crash.
    """
    host = extract_host(target)
    base = target if "://" in target else f"https://{target}"
    out: dict = {"target": target, "host": host, "sections": {}}
    headers_fn = RECON_FETCHERS["headers"]  # type: ignore[operator]
    text_fn = RECON_FETCHERS["text"]  # type: ignore[operator]
    dns_fn = RECON_FETCHERS["dns"]  # type: ignore[operator]
    for name, fn in (("headers", lambda: headers_fn(base)),
                     ("robots.txt", lambda: text_fn(f"{base.rstrip('/')}/robots.txt")),
                     ("sitemap.xml", lambda: text_fn(f"{base.rstrip('/')}/sitemap.xml"))):
        try:
            out["sections"][name] = {"ok": True, "data": fn()}
        except Exception as exc:  # noqa: BLE001 — recon failure is data
            out["sections"][name] = {"ok": False, "error": str(exc)[:500]}
    try:
        out["sections"]["dns"] = {"ok": True, "data": dns_fn(host) if host else []}
    except Exception as exc:  # noqa: BLE001
        out["sections"]["dns"] = {"ok": False, "error": str(exc)[:500]}
    return out


# ------------------------------------------------- downloads (SG-0652)
#
# Authorized browser downloads: the route is the authoritative gate
# (every navigate/download URL is validated before anything runs);
# this module holds the pure validator and the server-side fetcher.
# The driver (browser_driver.mjs) is never involved: download actions
# are handled here, never forwarded to it. No download ever lands on
# an arbitrary local path — the destination is always
# <profile_root>/<run.id>/downloads/ and the file is served only to
# the run owner (see api_routes/security_routes.py).

# Save-time extension -> allowed Content-Type gate. This is the ONLY
# extension set for downloads: it deliberately does NOT reuse the
# script-bearing upload set (no html/js/py/php/sh, no svg, no
# archives, no executables) — see ARCHITECTURE.md §6.7.
DOWNLOAD_ALLOWED_TYPES: dict[str, frozenset[str]] = {
    "pdf": frozenset({"application/pdf"}),
    "txt": frozenset({"text/plain"}),
    "csv": frozenset({"text/csv"}),
    "json": frozenset({"application/json"}),
    "md": frozenset({"text/markdown"}),
    "xml": frozenset({"application/xml", "text/xml"}),
    "png": frozenset({"image/png"}),
    "jpg": frozenset({"image/jpeg"}),
    "jpeg": frozenset({"image/jpeg"}),
    "gif": frozenset({"image/gif"}),
    "webp": frozenset({"image/webp"}),
    "mp3": frozenset({"audio/mpeg"}),
    "wav": frozenset({"audio/wav", "audio/x-wav"}),
    "ogg": frozenset({"audio/ogg"}),
}
DOWNLOAD_MAX_REDIRECTS = 5
DOWNLOAD_CHUNK_SIZE = 65536
_FILENAME_BAD_CHARS = re.compile(r"[^A-Za-z0-9._-]+")
# MIME types the magic sniff must never let through, whatever the
# extension or the declared Content-Type claims: markup, scripts,
# executables and archives (type-confusion / polyglot smuggling).
_DOWNLOAD_MAGIC_BLOCKED = frozenset({
    "text/html", "application/xhtml+xml", "image/svg+xml",
    "application/javascript", "text/javascript",
    "text/x-python", "text/x-shellscript", "application/x-sh",
    "application/x-executable", "application/x-dosexec",
    "application/x-msdos-program", "application/x-sharedlib",
    "application/zip", "application/x-tar", "application/gzip",
    "application/x-gzip", "application/x-7z-compressed",
    "application/x-rar-compressed",
})


def validate_download_url(url: str, allowlist: list[str]) -> str:
    """Validate one URL for a browser navigate/download.

    Raises ValueError on the first failure: scheme must be http/https,
    no username/password in the URL, non-empty host, and the host must
    match the allowlist via check_scope. check_scope alone cannot see
    the scheme (ftp:// on an allowlisted host would pass it), so the
    scheme rule here is what blocks ftp:// and friends. Ports ARE
    visible to check_scope (SG-0652, D-BR-7): a bare host pattern
    admits only the scheme default port, a pinned ``host:port``
    pattern only its port. Returns the URL unchanged on success.
    """
    raw = (url or "").strip()
    parsed = urlparse(raw)
    if parsed.scheme.lower() not in ("http", "https"):
        raise ValueError(f"download URL scheme must be http or https: {raw[:200]}")
    if parsed.username or parsed.password:
        raise ValueError("download URL must not contain credentials")
    if not parsed.hostname:
        raise ValueError("download URL must contain a host")
    if not check_scope(raw, allowlist):
        raise ValueError(f"download URL host is out of scope: {parsed.hostname}")
    return raw


def sanitize_download_filename(name: str) -> str:
    """Sanitise a download filename: basename only, safe chars, and an
    allowlisted extension. Raises ValueError when unusable (empty, a
    bare dot-name, no extension, or a disallowed extension)."""
    base = Path(name or "").name
    if not base or base in (".", ".."):
        raise ValueError("download filename is empty")
    safe = _FILENAME_BAD_CHARS.sub("_", base).lstrip(".")
    if not safe or safe in (".", ".."):
        raise ValueError("download filename is empty after sanitising")
    ext = safe.rsplit(".", 1)[-1].lower() if "." in safe else ""
    if ext not in DOWNLOAD_ALLOWED_TYPES:
        raise ValueError(f"download extension not allowed: .{ext or '(none)'}")
    return safe


def _download_filename(url: str, headers: dict) -> str:
    """Filename for a download: the URL path basename first, falling
    back to a Content-Disposition filename when the path carries none.
    Both go through sanitize_download_filename (allowlisted extension
    required either way)."""
    path_name = Path(urlparse(url).path).name
    if path_name:
        try:
            return sanitize_download_filename(path_name)
        except ValueError:
            pass  # no usable extension in the path: try Content-Disposition
    disposition = str(headers.get("content-disposition") or "")
    match = re.search(r"filename\*?=(?:UTF-8''|\"?)([^\";]+)", disposition,
                      flags=re.IGNORECASE)
    if match:
        return sanitize_download_filename(match.group(1).strip().strip("\""))
    raise ValueError("download URL carries no filename")


class _DownloadRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Re-run validate_download_url on every redirect hop, and stop
    after DOWNLOAD_MAX_REDIRECTS hops."""

    def __init__(self, patterns: list[str]):
        self._patterns = list(patterns)
        self._hops = 0

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        self._hops += 1
        if self._hops > DOWNLOAD_MAX_REDIRECTS:
            raise ValueError(
                f"download redirected more than {DOWNLOAD_MAX_REDIRECTS} times")
        validate_download_url(newurl, self._patterns)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _default_download_fetch(url: str, patterns: list[str]):
    """Production fetcher: urllib with the re-validating redirect
    handler. Returns (headers, body) — headers lower-cased, body a
    file-like object the caller must close. The URL itself was already
    validated by fetch_download; every redirect hop is validated here.
    """
    opener = urllib.request.build_opener(_DownloadRedirectHandler(patterns))
    req = urllib.request.Request(
        url, headers={"User-Agent": "Sangam-Browser-Download/1.0"})
    resp = opener.open(req, timeout=30.0)  # noqa: S310 — allowlisted URL only
    headers = {str(k).lower(): v for k, v in resp.headers.items()}
    return headers, resp


# Injectable fetcher: tests replace this; production uses the default.
# Protocol: fetcher(url, patterns) -> (headers dict, body). The body is
# a file-like object with .read(n) or an iterable of bytes chunks.
DOWNLOAD_FETCHERS: dict[str, object] = {
    "download": _default_download_fetch,
}


_download_magic = None


def _magic_blocked(path: Path) -> str | None:
    """Magic-sniff a saved file; return the detected MIME type when it
    is one of the blocked types, else None. Tries api_routes/common.py
    _get_magic() first, then a direct python-magic import (the direct
    import stays as a belt-and-braces fallback — REF-11 fixed
    _get_magic's lazy init, which used to never return an instance).
    Degrades to None when neither is available (extension +
    Content-Type gates still apply)."""
    global _download_magic
    try:
        from .api_routes.common import _get_magic
        magic = _get_magic()
        if magic is not None:
            detected = str(magic.from_file(str(path)) or "").split(";")[0].strip().lower()
            return detected if detected in _DOWNLOAD_MAGIC_BLOCKED else None
    except Exception:  # noqa: BLE001 — magic is a best-effort sniff
        pass
    try:
        if _download_magic is None:
            import magic as _magic_mod
            _download_magic = _magic_mod.Magic(mime=True)
        detected = str(_download_magic.from_file(str(path)) or "").split(";")[0].strip().lower()
        return detected if detected in _DOWNLOAD_MAGIC_BLOCKED else None
    except Exception:  # noqa: BLE001 — magic is a best-effort sniff
        return None


def fetch_download(url: str, dest_dir: str | Path, patterns: list[str],
                   max_bytes: int | None = None,
                   fetcher: Callable[[str, list[str]], tuple[dict, BinaryIO | object]] | None = None) -> dict:
    """Fetch one allowlisted URL into dest_dir under the SG-0652 gates.

    Validates the URL, then: Content-Length pre-check aborts an
    oversize file before any bytes are read; the body is streamed in
    64 KiB chunks and aborted over ``max_bytes`` (default
    settings.MAX_UPLOAD_SIZE_MB, 25 MiB); the declared Content-Type,
    when present, must match the extension's allowlist; a magic sniff
    rejects markup/script/executable/archive bytes whatever the
    extension claims. Bytes land in a temp file and are atomically
    renamed into place, so a rejected download never leaves a partial
    file behind. Returns {"filename", "size_bytes", "content_type",
    "source_url"}. Raises ValueError on every rejection.
    """
    from .config import settings  # lazy: avoids import-order coupling

    if max_bytes is None:
        max_bytes = settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024
    validate_download_url(url, patterns)
    dest = Path(dest_dir)
    dest.mkdir(parents=True, exist_ok=True)
    # Extension gate runs BEFORE any fetch when the URL path carries a
    # filename with an extension: a disallowed type (.exe/.js/...) is
    # rejected without touching the network at all. A path with no
    # extension defers to the Content-Disposition fallback after the
    # fetch (see _download_filename).
    path_name = Path(urlparse(url).path).name
    pre_filename = (sanitize_download_filename(path_name)
                    if path_name and "." in path_name else None)
    fetch = fetcher or DOWNLOAD_FETCHERS["download"]  # type: ignore[operator]
    raw_headers, body = fetch(url, list(patterns))  # type: ignore[operator]
    headers = {str(k).lower(): v for k, v in dict(raw_headers).items()}
    try:
        declared = headers.get("content-length")
        if declared is not None:
            try:
                declared_size = int(str(declared).strip())
            except ValueError:
                declared_size = None
            if declared_size is not None and declared_size > max_bytes:
                raise ValueError(
                    f"download exceeds {max_bytes} byte cap "
                    f"(Content-Length {declared_size})")
        filename = pre_filename or _download_filename(url, headers)
        content_type = str(headers.get("content-type") or "").split(";")[0].strip().lower()
        allowed_mimes = DOWNLOAD_ALLOWED_TYPES[filename.rsplit(".", 1)[-1].lower()]
        if content_type and content_type not in allowed_mimes:
            raise ValueError(
                f"download Content-Type {content_type} does not match "
                f".{filename.rsplit('.', 1)[-1].lower()}")
        tmp_path = dest / f".download-{uuid.uuid4().hex}.tmp"
        size = 0
        try:
            with open(tmp_path, "wb") as fh:
                if hasattr(body, "read"):
                    while True:
                        chunk = body.read(DOWNLOAD_CHUNK_SIZE)
                        if not chunk:
                            break
                        size += len(chunk)
                        if size > max_bytes:
                            raise ValueError(
                                f"download exceeds {max_bytes} byte cap")
                        fh.write(chunk)
                else:  # iterable of chunks
                    for chunk in body:  # type: ignore[union-attr]
                        if not chunk:
                            continue
                        size += len(chunk)
                        if size > max_bytes:
                            raise ValueError(
                                f"download exceeds {max_bytes} byte cap")
                        fh.write(chunk)
        except ValueError:
            tmp_path.unlink(missing_ok=True)
            raise
        blocked = _magic_blocked(tmp_path)
        if blocked is not None:
            tmp_path.unlink(missing_ok=True)
            raise ValueError(
                f"download content detected as {blocked}, not allowed")
        final = dest / filename
        if final.exists():
            stem, ext = filename.rsplit(".", 1)
            n = 1
            while (dest / f"{stem}_{n}.{ext}").exists():
                n += 1
            filename = f"{stem}_{n}.{ext}"
            final = dest / filename
        if final.resolve().parent != dest.resolve():
            tmp_path.unlink(missing_ok=True)
            raise ValueError("download destination escapes the downloads directory")
        tmp_path.replace(final)
        return {"filename": filename, "size_bytes": size,
                "content_type": content_type or sorted(allowed_mimes)[0],
                "source_url": url}
    finally:
        close = getattr(body, "close", None)
        if callable(close):
            try:
                close()
            except Exception:  # noqa: BLE001 — close failure is not a fetch failure
                pass


# ------------------------------------------------------ execution isolation

WORKSPACE_FALLBACK_WARNING = (
    "Docker is not available on this machine: this run executed under "
    "workspace confinement only (cwd pinned to the run workspace, "
    "scrubbed environment, command timeout). It did NOT "
    "run in an isolated container. Install Docker for container isolation."
)
DOCKER_IMAGE = "sangam/security-runner:latest"


@dataclass
class IsolationResult:
    isolation: str  # "docker" | "workspace-fallback"
    warning: str = ""
    image_used: str = ""
    stdout: str = ""
    stderr: str = ""
    returncode: int | None = None


def docker_available() -> bool:
    return shutil.which("docker") is not None


def run_isolated_command(command: list[str], workspace_dir: str | Path,
                         timeout: float = 120.0,
                         docker_present: bool | None = None) -> IsolationResult:
    """Run a tool command under the best available isolation.

    Docker path: ephemeral container (``--rm``), no host mounts except
    an optional read-only workspace mount, image recorded on the run.
    Network is NOT cut off (tools must reach the allowlisted target);
    the guardrail is the scope check that runs before invocation.
    Fallback path: subprocess pinned to the workspace dir with a
    scrubbed environment — and the warning is ALWAYS recorded, never
    silent. ``docker_present`` is injectable so tests can force either
    backend without a real Docker daemon.
    """
    ws = Path(workspace_dir)
    ws.mkdir(parents=True, exist_ok=True)
    present = docker_present if docker_present is not None else docker_available()
    if present:
        docker_cmd = ["docker", "run", "--rm",
                      "-v", f"{ws}:/workspace:ro", DOCKER_IMAGE] + list(command)
        try:
            proc = subprocess.run(docker_cmd, capture_output=True, text=True,
                                  timeout=timeout)
            return IsolationResult(isolation="docker", image_used=DOCKER_IMAGE,
                                   stdout=proc.stdout[-4000:], stderr=proc.stderr[-2000:],
                                   returncode=proc.returncode)
        except (subprocess.TimeoutExpired, OSError) as exc:
            return IsolationResult(isolation="docker", image_used=DOCKER_IMAGE,
                                   stderr=str(exc)[:2000], returncode=None)
    env = {"PATH": "/usr/bin:/bin", "HOME": str(ws)}
    try:
        proc = subprocess.run(list(command), capture_output=True, text=True,
                              timeout=timeout, cwd=str(ws), env=env)
        return IsolationResult(isolation="workspace-fallback",
                               warning=WORKSPACE_FALLBACK_WARNING,
                               stdout=proc.stdout[-4000:], stderr=proc.stderr[-2000:],
                               returncode=proc.returncode)
    except (subprocess.TimeoutExpired, OSError) as exc:
        return IsolationResult(isolation="workspace-fallback",
                               warning=WORKSPACE_FALLBACK_WARNING,
                               stderr=str(exc)[:2000], returncode=None)
