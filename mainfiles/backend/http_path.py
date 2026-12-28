"""Canonical HTTP request path for security decisions.

FIX11-SEC: the guards that decide by path spelling — CSRF
exemptions, PAT scope patterns, rate-limit tiers, body-limit
tiers, the loopback-only docs gate — each compared the raw
``scope["path"]`` against literal prefixes. A spelling the router
or a proxy resolves to the same handler but the guard reads
differently (``/api/public/../devices/...``,
``/api/./devices/pairing``, ``/api//auth/login``,
``/api/auth/login/.``) therefore got the *other* spelling's
decision: CSRF skipped as "public", a strict rate tier missed,
a PAT pattern unmatched. Every path-based guard now decides on
this one canonical form: dot segments resolved, duplicate
slashes collapsed, a trailing ``/.`` dropped. Percent-escapes
are already decoded by the server before routing, so they are
not decoded again here (a literal ``%2F`` in a segment must stay
one segment). The result always starts with ``/`` and never
ends with one (except the root itself), matching how the route
table spells paths.
"""
from __future__ import annotations

import posixpath
import re


def normalize_http_path(path: str | None) -> str:
    raw = path or "/"
    # RAV-A: unreserved percent-escapes (%2D hyphen, %5F
    # underscore, %2E dot, alphanumerics) are the same
    # character to a resolving router/proxy, so a guard
    # reading them literally got the other spelling's
    # decision. Reserved escapes (%2F) stay literal: they
    # are one segment, not a separator.
    raw = re.sub(
        r"%([0-9A-Fa-f]{2})",
        lambda m: chr(int(m.group(1), 16))
        if chr(int(m.group(1), 16)).isalnum()
        or chr(int(m.group(1), 16)) in "-._~"
        else m.group(0), raw)
    if not raw.startswith("/"):
        raw = "/" + raw
    # posixpath.normpath resolves "." / ".." and collapses "//"
    # (keeping exactly two leading slashes for POSIX network
    # paths — collapse that too, a request path is not one).
    normalized = posixpath.normpath(raw)
    while normalized.startswith("//"):
        normalized = normalized[1:]
    if not normalized.startswith("/"):
        normalized = "/" + normalized
    return normalized
