"""FIX4-SEC white-box regression tests (phases stopped, fix only).

Each test pins a defect found in the round-4 security sweep; all
credentials below are synthetic. See docs/planning/fix4/SECURITY.md.
"""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path
from types import SimpleNamespace

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

import pytest  # noqa: E402
from fastapi import HTTPException  # noqa: E402

# ------------------------------------------------------------------ CSRF

class _Req:
    def __init__(self, cookies, headers, path="/api/quick-notes"):
        self.method = "POST"
        self.cookies = cookies
        self.headers = headers
        self.url = SimpleNamespace(path=path)


def _csrf(cookies, headers):
    from backend.auth import verify_csrf

    return asyncio.run(verify_csrf(_Req(cookies, headers)))


def test_csrf_session_cookie_without_csrf_cookie_fails_closed():
    # Was: allowed (check keyed on the CSRF cookie, not the session).
    with pytest.raises(HTTPException) as exc:
        _csrf({"sangam_session": "tok"}, {})
    assert exc.value.status_code == 403


def test_csrf_fake_pat_header_does_not_skip_cookie_session():
    # Was: allowed — x-api-key sg_pat_ skipped CSRF while ordinary
    # routes ignored the header and authenticated by session cookie.
    with pytest.raises(HTTPException) as exc:
        _csrf({"sangam_session": "tok", "sangam_csrf": "c"},
              {"x-api-key": "sg_pat_fakefakefake"})
    assert exc.value.status_code == 403


def test_csrf_pat_header_without_session_still_exempt():
    _csrf({}, {"x-api-key": "sg_pat_fakefakefake"})  # no raise
    _csrf({}, {"authorization": "Bearer sg_pat_fakefakefake"})


def test_csrf_double_submit_still_passes():
    _csrf({"sangam_session": "tok", "sangam_csrf": "c"},
          {"X-CSRF-Token": "c"})


# ------------------------------------------------------------- rate limits

def test_rate_limit_canonical_path_alias():
    from backend.ratelimit import ENDPOINT_LIMITS, canonical_path

    assert canonical_path("/api/v1/auth/login") == "/api/auth/login"
    assert canonical_path("/api/auth/login") == "/api/auth/login"
    assert canonical_path("/v1/chat/completions") == "/v1/chat/completions"
    # The strict tier now applies under the alias spelling too.
    assert ENDPOINT_LIMITS[canonical_path("/api/v1/auth/forgot-password")]


def test_rate_limit_middleware_alias_shares_bucket():
    """5 logins via /api + 1 via /api/v1 = 429 (one shared bucket)."""
    import backend.ratelimit as rl
    from backend.ratelimit_redis import MemoryStore

    async def run():
        seen = []

        async def app(scope, receive, send):
            seen.append(scope["path"])
            await send({"type": "http.response.start", "status": 200,
                        "headers": []})
            await send({"type": "http.response.body", "body": b"ok"})

        mw = rl.RateLimitMiddleware(app)
        mw.store = MemoryStore()
        old = rl.TEST_MODE
        rl.TEST_MODE = False
        try:
            statuses = []
            for path in ["/api/auth/login"] * 5 + ["/api/v1/auth/login"]:
                sent = []

                async def send(msg, sent=sent):
                    sent.append(msg)

                scope = {"type": "http", "method": "POST", "path": path,
                         "headers": [], "client": ("203.0.113.9", 1)}
                await mw(scope, None, send)
                statuses.append(sent[0]["status"])
            return statuses
        finally:
            rl.TEST_MODE = old

    assert asyncio.run(run()) == [200] * 5 + [429]


def test_memory_store_buckets_bounded_and_security_kept():
    from backend.ratelimit_redis import _MAX_BUCKETS, MemoryStore

    async def run():
        store = MemoryStore()
        await store.record_hit("login_fail:victim", 900)
        for i in range(_MAX_BUCKETS + 500):
            await store.check_limit(f"ip:203.0.113.9:/api/x{i}", 60, 60)
        assert len(store._buckets) <= _MAX_BUCKETS + 1
        # Flooding distinct keys must not evict the lockout counter.
        assert "login_fail:victim" in store._buckets

    asyncio.run(run())


# ------------------------------------------------------------ secret scrub

@pytest.mark.parametrize("sample", [
    "key sg_pat_" + "A" * 32 + " end",
    "sg_page_" + "B" * 32,
    "sg_embed_" + "C" * 32,
    "redis://:supersecretpassword@127.0.0.1:6379/0",
    "export AWS_SECRET_ACCESS_KEY=wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY",
    "SharedAccessKey=ABC123+/abcDEF456=",
    "Pwd=myPassword123;",
    "-----BEGIN PGP PRIVATE KEY BLOCK-----\nabc123\n"
    "-----END PGP PRIVATE KEY BLOCK-----",
    "r8_" + "d" * 32,
    "xai-" + "e" * 32,
    "pplx-" + "f" * 32,
])
def test_scrub_new_shapes_both_sets(sample):
    from backend.contracts import redact_error_message
    from backend.response_events import redact_secrets

    for out in (redact_secrets(sample), redact_error_message(sample)):
        assert "supersecretpassword" not in out
        assert "wJalrXUtnFEMI" not in out
        assert "ABC123" not in out
        assert "myPassword123" not in out
        assert "abc123" not in out
        for marker in ("sg_pat_AAAA", "sg_page_BBBB", "sg_embed_CCCC",
                       "r8_dddd", "xai-eeee", "pplx-ffff"):
            assert marker not in out


def test_scrub_keeps_ordinary_text():
    from backend.response_events import redact_secrets

    assert redact_secrets("model qwen2.5:0.5b key=theme") == \
        "model qwen2.5:0.5b key=theme"


# ------------------------------------------------------- workflow webhook

def test_workflow_webhook_token_hashed_at_rest():
    from backend.api_routes.workflows_routes import (
        _new_webhook_token,
        _webhook_token_matches,
    )
    from backend.token_hash import hash_token

    raw, stored = _new_webhook_token()
    assert stored == hash_token(raw) and stored != raw
    assert len(stored) == 64
    assert _webhook_token_matches(stored, raw)
    assert not _webhook_token_matches(stored, raw + "x")
    assert not _webhook_token_matches(stored, "")
    assert not _webhook_token_matches(None, raw)
    # Legacy plaintext rows still verify (upgraded on first use).
    assert _webhook_token_matches("legacy-plaintext-token",
                                  "legacy-plaintext-token")
    assert not _webhook_token_matches("legacy-plaintext-token", "nope")


# ------------------------------------------------------------ owner scope

def test_notebook_note_source_owner_checked():
    from backend.api_routes.notebooks_routes import _full_source_text

    note = SimpleNamespace(user_id="other-user", content="secret note")

    class _Db:
        async def get(self, _model, _ref):
            return note

    source = SimpleNamespace(kind="note", ref="n1", user_id="owner",
                             file_id=None)
    text, unavailable = asyncio.run(
        _full_source_text(_Db(), source, ""))
    assert text is None and unavailable == "Note not found."

    note.user_id = "owner"
    text, unavailable = asyncio.run(
        _full_source_text(_Db(), source, ""))
    assert text == "secret note" and unavailable is None


# ------------------------------------------------------------- CSV / XML

def test_budget_csv_formula_cells_neutralised():
    from backend.api_routes.budget_routes import _csv_cell

    assert _csv_cell("=2+5") == "'=2+5"
    assert _csv_cell("+cmd") == "'+cmd"
    assert _csv_cell("-cmd") == "'-cmd"
    assert _csv_cell("@SUM(A1)") == "'@SUM(A1)"
    assert _csv_cell("\t=2+5") == "'\t=2+5"
    assert _csv_cell("qwen2.5") == "qwen2.5"
    assert _csv_cell(42) == 42
    assert _csv_cell("") == ""


def test_drawio_entity_refused():
    from backend.diagrams import import_drawio

    payload = (
        '<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "boom">]>'
        '<mxGraphModel><root>'
        '<mxCell id="1" vertex="1" value="&a;"/></root></mxGraphModel>')
    out = import_drawio(payload)
    assert any("ENTITY" in w for w in out["warnings"])
    assert "boom" not in out["mermaid"]


def test_media_proxy_rejects_out_of_range_port():
    """CONNECT with port 99999 gets a clean 400, not a dead thread."""
    import socket
    import threading

    from backend.media_fetch import _PinnedProxy

    with _PinnedProxy(resolver=lambda _host: ["93.184.216.34"],
                      is_public=lambda _addr: True) as proxy:
        with socket.create_connection(("127.0.0.1", proxy.port),
                                      timeout=5) as sock:
            sock.sendall(b"CONNECT example.com:99999 HTTP/1.1\r\n"
                         b"Host: example.com\r\n\r\n")
            reply = sock.recv(4096)
        assert b"400" in reply
        # Userinfo-shaped CONNECT authority is refused too.
        with socket.create_connection(("127.0.0.1", proxy.port),
                                      timeout=5) as sock:
            sock.sendall(b"CONNECT user@example.com:443 HTTP/1.1\r\n"
                         b"Host: example.com\r\n\r\n")
            reply = sock.recv(4096)
        assert b"400" in reply
    assert threading.active_count() >= 1  # sanity: no hang above
