"""FIX11-SEC (fix-and-perfect round 11, security): regression pins.

Defects found by the sweep and fixed here:
1. A read/chat/notify/admin-lite PAT could use GET surfaces that
   disclose or mint credential material: GET /devices/pairing
   returns the live pairing code (present it, get approved as the
   phone, claim a full device token — scope escalation), the
   connector OAuth authorize/callback GETs mint state and store
   the exchanged token, GET /chats/{id}/share returns the live
   share-link token, and the provider model-refresh GET fetches
   with the stored key. Session-only now, every scope.
2. Path-spelling guards (CSRF exemptions, PAT patterns, rate and
   body tiers, docs gate) compared raw paths, so dot-segment /
   duplicate-slash spellings got the other spelling's decision
   (``/api/public/../devices/...`` skipped CSRF as "public").
   One canonical form decides everywhere now.
3. Pairing claim exactly-once held only for the shared in-memory
   object; two concurrent claims hydrating separate objects from
   the DB row both read "approved" and both minted device
   tokens. Consumption is a conditional UPDATE now.
4. Loopback trust failed open: a missing peer counted as
   loopback, and any "127."-prefixed name did too.
5. Operator origins were interpolated raw into CSP connect-src;
   a malformed entry was directive injection through config.
6. Secret scrub: contracts had drifted from response_events
   (webhook/callback URL labels), and session=/api-key space
   labels, unquoted Digest response=, passwd space forms,
   GitLab/Square/Shopify/AWS-prefix/Google-refresh/PayPal
   shapes and SSH2 PEM headers rode through both.
7. My-data settings export scrubbed top-level keys only; a
   secret nested under an innocent key rode along whole.

White-box unauth sweep (recorded in FIX11-SEC.md): 1,371
method+path routes, 1,343 answered 401 unauthenticated, the
rest are the intended public capability/liveness surfaces.

SAFETY: synthetic secrets only; no network.
"""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"

import pytest  # noqa: E402

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


# ---------------------------------------------------------------------------
# 1. PAT safe-method escalation
# ---------------------------------------------------------------------------

def test_pat_cannot_use_credential_get_surfaces():
    from backend.account_security import pat_allows

    blocked = [
        ("GET", "/api/devices/pairing"),
        ("GET", "/api/devices/pairing/pair-1"),
        ("GET", "/api/devices"),
        ("GET", "/api/devices/discovery"),
        ("GET", "/api/devices/cert"),
        ("GET", "/api/connectors/notion/authorize"),
        ("GET", "/api/connectors/notion/callback"),
        ("GET", "/api/chats/abcdef012345/share"),
        ("GET", "/api/settings/providers/openai/models/refresh"),
        # Canonical spellings cannot slip the patterns.
        ("GET", "/api/./devices/pairing"),
        ("GET", "/api/devices/./pairing"),
        ("GET", "/api//devices/pairing"),
        ("GET", "/api/v1/devices/pairing"),
        ("GET", "/api/connectors/./notion/authorize"),
    ]
    for scopes in (["read"], ["chat"], ["notify"], ["admin-lite"],
                   ["read", "chat", "admin-lite"]):
        for method, path in blocked:
            assert not pat_allows(scopes, method, path), (scopes, path)

    # Ordinary reads and the chat/notify writes still work.
    assert pat_allows(["read"], "GET", "/api/chats")
    assert pat_allows(["read"], "GET", "/api/connectors")
    assert pat_allows(["read"], "GET", "/api/auth/me")
    assert pat_allows(["chat"], "POST", "/api/chat/stream")
    assert pat_allows(["notify"], "POST", "/api/notify")
    assert pat_allows(["admin-lite"], "POST", "/api/chats")


# ---------------------------------------------------------------------------
# 2. Canonical path decisions
# ---------------------------------------------------------------------------

def test_normalize_http_path():
    from backend.http_path import normalize_http_path

    assert normalize_http_path("/api/public/../devices/x") == \
        "/api/devices/x"
    assert normalize_http_path("/api/./devices/pairing") == \
        "/api/devices/pairing"
    assert normalize_http_path("/api//auth/login") == "/api/auth/login"
    assert normalize_http_path("/api/auth/login/.") == "/api/auth/login"
    assert normalize_http_path("/") == "/"
    assert normalize_http_path("") == "/"
    assert normalize_http_path("/docs") == "/docs"


def _csrf_request(path, cookies=None):
    from starlette.requests import Request

    headers = [(b"host", b"testserver")]
    if cookies:
        headers.append((b"cookie", cookies.encode()))
    return Request({
        "type": "http", "method": "POST", "path": path,
        "headers": headers, "query_string": b"",
    })


def test_csrf_public_prefix_cannot_be_borrowed_by_dot_segments():
    from fastapi import HTTPException

    from backend.auth import verify_csrf

    cookie = "sangam_session=synthetic-session; sangam_csrf=synthetic"
    # Resolves to a cookie-authenticated state change: CSRF applies.
    with pytest.raises(HTTPException) as exc:
        asyncio.run(verify_csrf(_csrf_request(
            "/api/public/../devices/pairing/start", cookie)))
    assert exc.value.status_code == 403
    # The real public surface and canonical login spelling still skip.
    asyncio.run(verify_csrf(_csrf_request("/api/public/page", cookie)))
    asyncio.run(verify_csrf(_csrf_request("/api/auth/./login", cookie)))


def test_rate_and_body_tiers_use_canonical_path():
    from backend.middleware.body_limit import (
        DEFAULT_BODY_LIMIT_BYTES,
        LARGE_BODY_LIMIT_BYTES,
        limit_for_path,
    )
    from backend.ratelimit import ENDPOINT_LIMITS, canonical_path

    assert canonical_path("/api/auth/./forgot-password") == \
        "/api/auth/forgot-password"
    assert canonical_path("/api//auth/login") in ENDPOINT_LIMITS
    # Large tier cannot be borrowed for an ordinary route, and the
    # real large surface keeps its tier under a dot spelling.
    assert limit_for_path("/api/artifacts/../user/settings") == \
        DEFAULT_BODY_LIMIT_BYTES
    assert limit_for_path("/api/./chat/stream") == LARGE_BODY_LIMIT_BYTES


def test_docs_gate_uses_canonical_path():
    from backend.lan_pairing import _is_docs_path

    assert _is_docs_path("/./docs")
    assert _is_docs_path("/docs/.")
    assert _is_docs_path("/openapi.json")
    assert not _is_docs_path("/api/docs")
    assert not _is_docs_path("/pair")


# ---------------------------------------------------------------------------
# 3. Pairing claim exactly once (conditional consumption)
# ---------------------------------------------------------------------------

def test_pairing_claim_consumes_approved_row_exactly_once(
        tmp_path, monkeypatch):
    import backend.api_routes.devices_routes  # noqa: F401 — registers routes
    from backend import lan_pairing
    from backend.config import settings
    from backend.database import (
        Base,
        get_engine,
        reset_engine_for_testing,
    )
    from backend.main import create_app
    from backend.ratelimit_redis import reset_rate_limit_store_for_testing
    from fastapi.testclient import TestClient

    monkeypatch.setattr(
        settings, "DATABASE_URL",
        f"sqlite+aiosqlite:///{tmp_path}/fix11.db")
    monkeypatch.delenv("SANGAM_BOUND_HOST", raising=False)
    monkeypatch.delenv("SANGAM_TLS", raising=False)
    reset_engine_for_testing()
    reset_rate_limit_store_for_testing()
    lan_pairing.PAIRINGS.clear()
    lan_pairing.reset_lan_gate_cache()

    async def _create_all():
        async with get_engine().begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    client = TestClient(create_app())
    creds = {"username": "fix11_user", "password": "StrongPass123!"}
    data = client.post("/api/auth/register", json=creds).json()
    h = {"Authorization": f"Bearer {data['access_token']}",
         "X-CSRF-Token": data["csrf_token"]}
    cur = client.get("/api/user/settings", headers=h).json()["settings"]
    r = client.put("/api/user/settings",
                   json={"settings": {**cur, "LAN_ENABLED": True}},
                   headers=h)
    assert r.status_code == 200, r.text
    lan_pairing.reset_lan_gate_cache()

    # The isolated sandbox may have no LAN address; pairing start
    # honestly refuses then, so pin a synthetic one.
    import backend.api_routes.devices_routes as devices_routes

    monkeypatch.setattr(devices_routes, "lan_ipv4_addresses",
                        lambda: ["192.168.1.10"])
    monkeypatch.setattr(devices_routes, "lan_only_virtual",
                        lambda: False)
    r = client.post("/api/devices/pairing/start",
                    json={"device_name": "Phone"}, headers=h)
    assert r.status_code == 200, r.text
    p = r.json()
    from urllib.parse import parse_qs, urlparse

    secret = parse_qs(urlparse(p["pair_url"]).fragment)["s"][0]
    phone = TestClient(create_app(), client=("192.168.1.50", 40000))
    r = phone.post("/api/devices/pairing/request",
                   json={"secret": secret, "device_name": "Phone"})
    assert r.status_code == 200, r.text
    r = client.post(f"/api/devices/pairing/{p['pairing_id']}/approve",
                    json={}, headers=h)
    assert r.status_code == 200, r.text

    # Simulate the restart race: the in-memory object is gone, so
    # the claim hydrates from the DB row — consumption must still
    # be single-use, and a second claim mints nothing.
    lan_pairing.PAIRINGS.clear()
    r = phone.post("/api/devices/pairing/claim",
                   json={"secret": secret})
    assert r.status_code == 200, r.text
    first_device = r.json()["device_id"]
    lan_pairing.PAIRINGS.clear()
    r = phone.post("/api/devices/pairing/claim",
                   json={"secret": secret})
    assert r.status_code == 404, r.text
    devices = client.get("/api/devices", headers=h).json()["devices"]
    assert [d["id"] for d in devices] == [first_device]


# ---------------------------------------------------------------------------
# 4. Loopback trust fails closed
# ---------------------------------------------------------------------------

def test_loopback_trust_fails_closed():
    from backend.lan_pairing import is_loopback_host, is_trusted_loopback

    assert not is_loopback_host(None)
    assert not is_loopback_host("")
    assert not is_loopback_host("127.0.0.1.evil.example")
    assert not is_loopback_host("192.168.1.50")
    assert is_loopback_host("127.0.0.1")
    assert is_loopback_host("127.0.0.2")
    assert is_loopback_host("::1")
    assert is_loopback_host("localhost")
    assert not is_trusted_loopback(None, "localhost")
    assert not is_trusted_loopback("127.0.0.1.evil.example", "localhost")
    assert is_trusted_loopback("127.0.0.1", "localhost:8001")


# ---------------------------------------------------------------------------
# 5. Operator origins cannot inject CSP directives
# ---------------------------------------------------------------------------

def test_malformed_origins_dropped_from_csp_and_env(monkeypatch):
    from backend.lan_pairing import (
        app_content_security_policy,
        extra_origins_from_env,
        valid_origin,
    )

    assert valid_origin("http://192.168.1.42:8001")
    assert valid_origin("https://sangam.example.com")
    assert not valid_origin("https://x.example; script-src *")
    assert not valid_origin("https://x.example/path")
    assert not valid_origin("https://user@x.example")
    assert not valid_origin("*")
    assert not valid_origin("javascript:alert(1)")

    csp = app_content_security_policy(
        ["https://x.example; script-src *", "http://192.168.1.42:8001"])
    assert "script-src *" not in csp
    assert "http://192.168.1.42:8001" in csp
    assert "ws://192.168.1.42:8001" in csp

    monkeypatch.setenv(
        "SANGAM_EXTRA_ORIGINS",
        "http://192.168.1.42:8001, https://x.example; script-src *, *")
    assert extra_origins_from_env() == ["http://192.168.1.42:8001"]


# ---------------------------------------------------------------------------
# 6. Secret scrub shapes + parity
# ---------------------------------------------------------------------------

_SYNTHETIC = [
    ("webhook_url=https://hooks.example.com/services/ABCDEFGHIJKLMNOP",
     "ABCDEFGHIJKLMNOP"),
    ('"webhook_url": "https://hooks.example.com/services/ABCDEFGHIJKLMNOP"',
     "ABCDEFGHIJKLMNOP"),
    ('"verification_code": "123456"', "123456"),
    ("totp_code=123456", "123456"),
    ("session=abcdef1234567890abcdef", "abcdef1234567890abcdef"),
    ("api key: abcdef1234567890", "abcdef1234567890"),
    ("access token abcdef1234567890", "abcdef1234567890"),
    ("Digest response=abcdef1234567890abcdef", "abcdef1234567890abcdef"),
    ("passwd hunter2x9", "hunter2x9"),
    ("gldt-12345678901234567890", "12345678901234567890"),
    ("glsoat-12345678901234567890", "12345678901234567890"),
    ("sq0atp-Example" + "1234567890abcd", "Example1234567890abcd"),
    ("shppa_abcdef1234567" + "890abcdef1234567890",
     "abcdef1234567890abcdef1234567890"),
    ("ABIAIOSFOD" + "NN7EXAMPLE", "ABIAIOSFOD" + "NN7EXAMPLE"),
    ("1//0eExampleRefresh" + "Token1234567890abcd",
     "0eExampleRefreshToken1234567890abcd"),
    ("access_token$production$1234567890abcdef$1234567890abcdef12",
     "1234567890abcdef12"),
    ("doo_v1_abcdef1234567890abcdef1234567890",
     "abcdef1234567890abcdef1234567890"),
    ("https://hooks.slack.com/trigg" + "ers/T123/456/abcdef1234567890",
     "abcdef1234567890"),
    ("-----BEGIN SSH2 ENCRY" + "PTED PRIVATE KEY----- example123456 "
     "-----END SSH2 ENCRYPTED PRIVATE KEY-----", "example123456"),
]


def test_secret_scrub_new_shapes_both_paths():
    from backend.contracts import redact_error_message
    from backend.response_events import redact_secrets

    for text, tail in _SYNTHETIC:
        assert tail not in redact_secrets(text), text
        assert tail not in redact_error_message(text), text

    # Ordinary prose survives.
    for text in ("api key rotation is scheduled for Monday",
                 "session notes from the workshop",
                 "the access token design doc is ready"):
        assert redact_secrets(text) == text
        assert redact_error_message(text) == text


# ---------------------------------------------------------------------------
# 7. Settings export scrub is recursive
# ---------------------------------------------------------------------------

def test_settings_export_scrub_recursive():
    from backend.personalization import scrub_settings_for_export

    blob = {
        "theme": "paper",
        "userVariables": {"api_key": "sk-" + "x" * 32, "city": "Pune"},
        "folderDefaults": [{"webhook_url": "https://hooks.example.com/x",
                            "name": "Inbox"}],
        "accountSystemPrompt": "use sk-" + "y" * 32 + " please",
        "nested": {"deep": {"session": "abcdef1234567890", "keep": 1}},
    }
    out = scrub_settings_for_export(blob)
    assert out["theme"] == "paper"
    assert out["userVariables"] == {"city": "Pune"}
    assert out["folderDefaults"] == [{"name": "Inbox"}]
    assert "sk-" + "y" * 32 not in out["accountSystemPrompt"]
    assert out["nested"] == {"deep": {"keep": 1}}
