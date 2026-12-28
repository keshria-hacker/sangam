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

from .child_process import run_capped_sync, scrubbed_child_env
from .jsonutil import dumps_bounded_list, dumps_bounded_value
from .python_child import no_window_kwargs
# FIX16-SPEED: the security_* tables live in the light
# security_models module so startup table registration does not
# compile this whole guardrail module; re-exported here unchanged.
from .security_models import (  # noqa: F401
    SecurityAllowlistTarget,
    SecurityAudit,
    SecurityCatalogSetting,
    SecurityFinding,
    SecurityRun,
)

# ------------------------------------------------------------- scope check

def _canonical_host(host: str) -> str:
    """One spelling per host (RAE-C): ``example.com.``,
    ``münchen.example`` and ``xn--mnchen-3ya.example`` are the
    same site, but scope proof judged spellings literally — an
    allowlisted host in another spelling was refused, and a
    deny entry could be spelled around wherever a broader allow
    matched. Both sides canonicalise here (IDNA2008, like the
    batch-read gate; deviation characters never merge)."""
    host = (host or "").strip().lower().rstrip(".")
    if host.startswith("[") and host.endswith("]"):
        host = host[1:-1]
    if "%" in host:
        # RAF-C: a browser percent-decodes the host before it
        # resolves (%65vil.example is evil.example); judge the
        # decoded spelling, like the approval preview shows.
        from urllib.parse import unquote

        host = unquote(host).rstrip(".")
    if ":" in host:
        # RAF-C: IPv6 spellings are one host (::1 ==
        # 0:0:0:0:0:0:0:1); compress to the canonical form so an
        # allowlisted own system can actually match.
        import ipaddress

        try:
            address = ipaddress.IPv6Address(host)
        except ValueError:
            return host
        # RAG-C: an IPv4-mapped IPv6 spelling is the IPv4 host it
        # embeds (::ffff:127.0.0.1 == 127.0.0.1) — judge one host,
        # whichever spelling the owner or the target used.
        if address.ipv4_mapped is not None:
            return str(address.ipv4_mapped)
        return address.compressed
    if host and re.fullmatch(
            r"(0[xX][0-9a-fA-F]+|\d+)"
            r"(\.(0[xX][0-9a-fA-F]+|\d+)){0,3}", host):
        # RAF-C: numeric IPv4 spellings (2130706433, 0x7f000001,
        # 0177.0.0.1) are the dotted quad they encode — the same
        # host the owner allowlisted, never a different one.
        try:
            return socket.inet_ntoa(socket.inet_aton(host))
        except OSError:
            pass
    if host and not host.isascii():
        try:
            import idna as _idna

            host = _idna.encode(host).decode("ascii")
        except Exception:  # noqa: BLE001 — fall through to stdlib
            if not any(c in host for c in "ßς\u200c\u200d"):
                try:
                    host = host.encode("idna").decode("ascii")
                except (UnicodeError, ValueError):
                    pass
    return host


def extract_host(target: str) -> str:
    """Host part of a URL or bare hostname, canonical, port stripped."""
    raw = (target or "").strip()
    if not raw:
        return ""
    parsed = urlparse(raw if "://" in raw else f"https://{raw}")
    return _canonical_host(parsed.hostname or "")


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
    host = _canonical_host(parsed.hostname or "")
    if not host:
        return False
    port = _effective_port(parsed)
    scheme = (parsed.scheme or "").lower()
    # RAG-C: scope is for http(s) self-tests only. A pinned port
    # pattern admitted ftp://host:21 / file://host:443 /
    # gopher://host:70 as "in scope" for the allowlisted host —
    # a different protocol is never the approved target.
    if scheme not in ("http", "https"):
        return False
    default_port = 443 if scheme == "https" else 80 if scheme == "http" else None
    for pattern in allowlist:
        pat = (pattern or "").strip().lower()
        if not pat:
            continue
        # RAF-C: an IPv6 pattern carries colons of its own —
        # "::1", "[::1]" and "[::1]:8443" were split at the last
        # colon into a nonsense host/port pair and could never
        # match the owner's own system. Brackets pin the port;
        # a bare multi-colon pattern is the host alone.
        host_pat, port_pat = pat, None
        if pat.startswith("[") and "]" in pat:
            host_pat, _, rest = pat[1:].partition("]")
            if rest.startswith(":") and rest[1:].isdigit():
                port_pat = int(rest[1:])
            elif rest:
                continue
        elif pat.count(":") == 1 \
                and pat.rpartition(":")[2].isdigit():
            host_pat, _, port_s = pat.rpartition(":")
            port_pat = int(port_s)
        if port_pat is not None:
            if port != port_pat:
                continue
        else:
            # Bare pattern: only the scheme's default port is in scope.
            if port is None or port == -1 or default_port is None \
                    or port != default_port:
                continue
        if host_pat.startswith("*."):
            base = _canonical_host(host_pat[2:])
            suffix = "." + base  # ".example.com"
            if base and host.endswith(suffix) and host != base:
                return True
        elif host == _canonical_host(host_pat):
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

def _recon_patterns(url: str) -> list[str]:
    """The one host:port a recon fetch may talk to (RAK-C).

    Derived from the fetch URL itself: the route already proved
    the target allowlisted, so a redirect may only stay on that
    exact host and port — never wander to another (possibly
    private) host the owner never approved."""
    parsed = urlparse((url or "").strip())
    if parsed.scheme.lower() not in ("http", "https") \
            or parsed.username or parsed.password \
            or not parsed.hostname:
        raise ValueError(
            "recon URL must be http(s) with a host and no credentials")
    host = _canonical_host(parsed.hostname)
    port = _effective_port(parsed)
    if port is None or port == -1:
        raise ValueError("recon URL port is invalid")
    shown = f"[{host}]" if ":" in host else host
    return [f"{shown}:{port}"]


class _ReconRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Re-validate every recon redirect hop (RAK-C): urllib's
    default following let an allowlisted target 302 the fetch
    to any other host and the body was read and returned."""

    def __init__(self, patterns: list[str]):
        self._patterns = list(patterns)
        self._hops = 0

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        self._hops += 1
        if self._hops > 5:
            raise ValueError("recon redirected more than 5 times")
        validate_download_url(newurl, self._patterns)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _recon_open(req, url: str, timeout: float):
    patterns = _recon_patterns(url)
    validate_download_url(url, patterns)
    # RAK seam: the request actually opened must be the validated
    # address, not merely a sibling parameter.
    validate_download_url(req.full_url, patterns)
    opener = urllib.request.build_opener(
        _ReconRedirectHandler(patterns))
    return opener.open(req, timeout=timeout)


def _default_fetch_text(url: str, timeout: float = 10.0) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": "Sangam-Security-Recon/1.0"})
    with _recon_open(req, url, timeout) as resp:  # noqa: S310 — allowlisted target only
        return resp.read(65536).decode("utf-8", "replace")


def default_fetch_headers(url: str) -> dict:
    req = urllib.request.Request(url, method="HEAD",
                                 headers={"User-Agent": "Sangam-Security-Recon/1.0"})
    with _recon_open(req, url, 10.0) as resp:  # noqa: S310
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
    raw = target if "://" in target else f"https://{target}"
    # RAK-C: robots.txt/sitemap live at the origin, and sign-in
    # details in the target spelling must never ride along —
    # appending to the target path/query fetched
    # /app/page?x=1/robots.txt with the credentials attached.
    parsed = urlparse(raw)
    if parsed.hostname:
        shown = (f"[{parsed.hostname}]" if ":" in parsed.hostname
                 else parsed.hostname)
        try:
            port = parsed.port
        except ValueError:
            port = None
        base = (f"{parsed.scheme.lower()}://{shown}"
                + (f":{port}" if port else ""))
    else:
        base = raw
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
    "Docker is not available on this machine: this run was NOT "
    "sandboxed. It ran on this computer with your account's "
    "permissions (working folder pinned to the run workspace, "
    "secret environment variables removed, output capped, timeout "
    "stops the whole process group). It did NOT run in an isolated "
    "container. Install Docker for container isolation."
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
    # SAFE-0 14a: output is capped while reading (not sliced after
    # an unbounded capture) and a timeout kills the whole process
    # group on both paths. The fallback env is the shared allowlist
    # scrub (the old PATH=/usr/bin:/bin broke Windows and dropped
    # locale/toolchain vars a tool legitimately needs).
    if present:
        docker_cmd = ["docker", "run", "--rm",
                      "-v", f"{ws}:/workspace:ro", DOCKER_IMAGE] + list(command)
        try:
            result = run_capped_sync(
                docker_cmd, timeout=timeout, cap_bytes=64 * 1024,
                env=scrubbed_child_env())
            return IsolationResult(
                isolation="docker", image_used=DOCKER_IMAGE,
                warning=("Ran in a Docker container with the workspace "
                         "mounted read-only. Network was NOT cut off "
                         "(the tool must reach its allowlisted target)."),
                stdout=result.stdout_text()[-4000:],
                stderr=result.stderr_text()[-2000:],
                returncode=result.returncode)
        except OSError as exc:
            return IsolationResult(isolation="docker", image_used=DOCKER_IMAGE,
                                   stderr=str(exc)[:2000], returncode=None)
    try:
        result = run_capped_sync(
            list(command), timeout=timeout, cwd=str(ws),
            cap_bytes=64 * 1024,
            env=scrubbed_child_env({"HOME": str(ws)}))
        return IsolationResult(isolation="workspace-fallback",
                               warning=WORKSPACE_FALLBACK_WARNING,
                               stdout=result.stdout_text()[-4000:],
                               stderr=result.stderr_text()[-2000:],
                               returncode=result.returncode)
    except OSError as exc:
        return IsolationResult(isolation="workspace-fallback",
                               warning=WORKSPACE_FALLBACK_WARNING,
                               stderr=str(exc)[:2000], returncode=None)
