"""Shared httpx client construction (Phase 5 P5-B).

Constructing ``httpx.AsyncClient()`` with the default ``verify=True``
reloads the CA bundle from disk (``load_verify_locations``) for every
transport — measured median 26.8 ms per client in a clean environment,
multiplied by each proxy transport when proxy env vars are set. The
model-list endpoints paid it on every call (~175 ms of a ~195 ms
``GET /api/models`` under load), and every provider streaming turn paid
it before the first token.

``async_client`` passes one process-wide SSL context, built by
``httpx.create_ssl_context()`` itself, so the trust store is exactly
the one httpx would have built per client (certifi bundle, or the
standard CA-bundle env vars httpx honours). Only the reload is
skipped; verification semantics are unchanged. Callers that pass their
own ``verify``/``cert``/``transport`` keep full control — the shared
context is only a default. Construction still goes through
``httpx.AsyncClient`` attribute lookup at call time, so existing test
patch points on ``httpx.AsyncClient`` keep working.

P38-LOCAL-MODEL: loopback must never ride a proxy. httpx honours
``HTTP_PROXY``/``ALL_PROXY`` for *every* host unless ``NO_PROXY``
names it, so on a machine with a proxy in the environment (VPN,
corporate network, dev tooling) every local engine — Ollama, LM
Studio, the smart gateway — silently became unreachable: the model
list came back empty and chat failed with a raw connection error,
while cloud providers kept working through the proxy. Browsers and
curl bypass loopback automatically; Sangam now does the same by
making sure ``NO_PROXY``/``no_proxy`` name ``localhost`` and
``127.0.0.1`` whenever a proxy is configured. This also repairs the
common ``[::1]`` bracketed-IPv6 ``NO_PROXY`` entry, which crashes
httpx 0.27.2 client construction outright (see websearch.py).
Existing entries are preserved; nothing is touched when no proxy is
configured. Fixing the environment (rather than each call site) also
covers clients Sangam does not construct itself — LiteLLM's, and the
raw ``httpx.get`` local-engine management calls.
"""

from __future__ import annotations

import os
import ssl
import threading
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:  # annotations only; RT-D keeps httpx off startup
    import httpx

# RT-D cold start: httpx (24 modules, plus httpcore/h11) is a
# first-request path, not a first-paint path. It is imported inside
# the constructors below, so importing this module — which provider,
# notify, webhook and tool modules do at their top — no longer pulls
# the HTTP stack into Sangam's startup import. The background warm-up
# in backend.main loads it during welcome/sign-in; a request sent
# before that finishes loads it inline on that one call.

_context: ssl.SSLContext | None = None
_context_lock = threading.Lock()

_PROXY_VARS = (
    "http_proxy", "https_proxy", "all_proxy",
    "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY",
)
_LOOPBACK_BYPASS = ("localhost", "127.0.0.1")


def ensure_loopback_proxy_bypass() -> None:
    """Make loopback bypass any configured proxy (P38-LOCAL-MODEL).

    Idempotent and cheap: reads the proxy env vars and only writes
    ``NO_PROXY``/``no_proxy`` when a proxy is set and an entry is
    missing or bracketed-IPv6-broken. Never logs values — a proxy URL
    may carry a credential.
    """
    if not any(os.environ.get(name) for name in _PROXY_VARS):
        return
    for name in ("NO_PROXY", "no_proxy"):
        current = os.environ.get(name, "")
        entries = [part.strip() for part in current.split(",") if part.strip()]
        # httpx 0.27.2 crashes constructing a client when a NO_PROXY
        # entry is bracketed IPv6 ("[::1]"); the bare form is the
        # spelling it parses. Other entries keep their exact form.
        fixed = [
            entry[1:-1] if entry.startswith("[") and entry.endswith("]")
            and ":" in entry else entry
            for entry in entries
        ]
        lowered = {entry.lower() for entry in fixed}
        for host in _LOOPBACK_BYPASS:
            if host not in lowered:
                fixed.append(host)
        updated = ",".join(fixed)
        if updated != current:
            os.environ[name] = updated


# Repair the environment at import: some clients are constructed by
# libraries (LiteLLM at import time) before Sangam builds its own.
ensure_loopback_proxy_bypass()


def shared_ssl_context() -> ssl.SSLContext:
    """The one SSL context every default-verified client shares.

    Built lazily on first use (importing this module must stay cheap
    and must not touch the filesystem) and exactly once, even under
    concurrent first calls from multiple threads.
    """
    global _context  # noqa: PLW0603 — process-wide cache (cf. memory retrieval pool cache)
    if _context is None:
        with _context_lock:
            if _context is None:
                import httpx  # noqa: PLC0415 — RT-D: off startup path

                _context = httpx.create_ssl_context()
    return _context


def async_client(**kwargs: Any) -> httpx.AsyncClient:
    """``httpx.AsyncClient`` without the per-client CA-bundle reload."""
    ensure_loopback_proxy_bypass()
    kwargs.setdefault("verify", shared_ssl_context())
    import httpx  # noqa: PLC0415 — RT-D: off startup path

    return httpx.AsyncClient(**kwargs)


def sync_client(**kwargs: Any) -> httpx.Client:
    """``httpx.Client`` without the per-client CA-bundle reload (P9-PERF).

    Same shared context as :func:`async_client`; the synchronous
    call sites (media/image engines, connector backends) paid the
    same reload per construction.
    """
    ensure_loopback_proxy_bypass()
    kwargs.setdefault("verify", shared_ssl_context())
    import httpx  # noqa: PLC0415 — RT-D: off startup path

    return httpx.Client(**kwargs)


async def capped_response_text(response: Any, *,
                               max_bytes: int = 16384,
                               max_chars: int | None = 2000) -> str:
    """FIX8-REL/SEC: read at most ``max_bytes`` of a streamed
    response and decode it (truncating, never raising on size).

    Webhook/notify senders only ever use the first 2,000 chars of
    a reply, but ``response.text[:2000]`` buffered the whole body
    first — a hostile or broken endpoint streaming gigabytes
    would OOM a weak laptop before the slice. Callers must pass a
    response from ``client.stream(...)`` so the body is not
    already downloaded; reading stops as soon as the cap is hit.
    """
    body = bytearray()
    async for chunk in response.aiter_bytes():
        body += chunk[:max_bytes - len(body)]
        if len(body) >= max_bytes:
            break
    text = bytes(body).decode(
        getattr(response, "encoding", None) or "utf-8",
        errors="replace")
    return text if max_chars is None else text[:max_chars]
