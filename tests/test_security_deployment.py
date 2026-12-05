"""P1 security theme: hosted-deployment review drift tests (SG-0152).

Pins the findings of docs/planning/SECURITY_DEPLOYMENT_REVIEW_2026-12-05.md:
no wildcard CORS origin, CSRF enforced for cookie sessions, security
headers present, local APIs require auth. Non-vacuous: each test fails if
the pinned configuration is widened.
"""
from __future__ import annotations

import asyncio
import os
from pathlib import Path
from types import SimpleNamespace

os.environ["TEST_MODE"] = "1"

import sys

import pytest
from fastapi import HTTPException

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend.auth import CSRF_COOKIE_NAME, CSRF_HEADER_NAME, verify_csrf  # noqa: E402
from backend.config import settings  # noqa: E402


def test_no_wildcard_cors_origins():
    """SG-0152: CORS is an explicit origin list — never '*'."""
    assert settings.ALLOWED_ORIGINS
    for origin in settings.ALLOWED_ORIGINS:
        assert origin != "*"
        assert "*" not in origin
        assert origin.startswith(("http://", "https://"))
        assert origin not in ("http://*", "https://*")


def test_extra_origins_reject_wildcard(monkeypatch):
    """SG-0152: a wildcard in SANGAM_EXTRA_ORIGINS is dropped, never merged.

    Builds a real app with a hostile env var and inspects the CORS
    middleware's allow_origins.
    """
    from fastapi.middleware.cors import CORSMiddleware

    from backend.main import create_app

    monkeypatch.setenv("SANGAM_EXTRA_ORIGINS",
                       "http://192.168.1.42:8001,*,http://evil.invalid")
    app = create_app()
    origins = []
    for entry in app.user_middleware:
        if entry.cls is CORSMiddleware:
            origins = list(entry.kwargs.get("allow_origins") or [])
    assert origins, "CORS middleware not found"
    assert "*" not in origins
    assert not any("*" in o for o in origins)
    assert "http://192.168.1.42:8001" in origins  # the good origin survives


def test_csrf_enforced_for_cookie_sessions():
    """SG-0152: a state-changing request with a session cookie but no
    matching CSRF header is refused; a matching header passes."""
    def _request(method="POST", cookies=None, headers=None):
        return SimpleNamespace(
            method=method,
            url=SimpleNamespace(path="/api/security/runs"),
            cookies=cookies or {},
            headers=headers or {},
        )

    # No cookie at all (Bearer clients): no CSRF risk, passes.
    asyncio.run(verify_csrf(_request()))
    # GET never needs CSRF.
    asyncio.run(verify_csrf(_request(method="GET", cookies={CSRF_COOKIE_NAME: "tok"})))
    # Cookie present, header missing -> 403.
    with pytest.raises(HTTPException) as exc:
        asyncio.run(verify_csrf(_request(cookies={CSRF_COOKIE_NAME: "tok-123"})))
    assert exc.value.status_code == 403
    # Cookie present, wrong header -> 403.
    with pytest.raises(HTTPException):
        asyncio.run(verify_csrf(_request(cookies={CSRF_COOKIE_NAME: "tok-123"},
                                         headers={CSRF_HEADER_NAME: "other"})))
    # Matching double-submit pair -> passes.
    asyncio.run(verify_csrf(_request(cookies={CSRF_COOKIE_NAME: "tok-123"},
                                    headers={CSRF_HEADER_NAME: "tok-123"})))


def _api_client(tmp_path, monkeypatch):
    import backend.api_routes.security_routes  # noqa: F401
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path}/test.db")
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def test_security_headers_present(tmp_path, monkeypatch):
    """SG-0152: every response carries the hardening headers."""
    client = _api_client(tmp_path, monkeypatch)
    with client:
        r = client.get("/api/health", headers={})
        assert r.headers.get("x-content-type-options") == "nosniff"
        assert r.headers.get("x-frame-options") == "DENY"
        assert r.headers.get("referrer-policy") == "strict-origin-when-cross-origin"
        assert "x-request-id" in {k.lower() for k in r.headers}


def test_local_apis_require_auth(tmp_path, monkeypatch):
    """SG-0152: unauthenticated calls to local APIs are refused."""
    client = _api_client(tmp_path, monkeypatch)
    with client:
        for path in ("/api/security/allowlist", "/api/security/runs",
                     "/api/skills/checks", "/api/models"):
            r = client.get(path)
            assert r.status_code == 401, f"{path} -> {r.status_code}"
