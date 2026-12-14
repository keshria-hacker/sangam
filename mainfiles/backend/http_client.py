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
"""

from __future__ import annotations

import ssl
import threading
from typing import Any

import httpx

_context: ssl.SSLContext | None = None
_context_lock = threading.Lock()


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
                _context = httpx.create_ssl_context()
    return _context


def async_client(**kwargs: Any) -> httpx.AsyncClient:
    """``httpx.AsyncClient`` without the per-client CA-bundle reload."""
    kwargs.setdefault("verify", shared_ssl_context())
    return httpx.AsyncClient(**kwargs)


def sync_client(**kwargs: Any) -> httpx.Client:
    """``httpx.Client`` without the per-client CA-bundle reload (P9-PERF).

    Same shared context as :func:`async_client`; the synchronous
    call sites (media/image engines, connector backends) paid the
    same reload per construction.
    """
    kwargs.setdefault("verify", shared_ssl_context())
    return httpx.Client(**kwargs)
