"""Round V lane B — residual CORS exposure + plain API errors.

Reproduced in real Chromium cross-origin (frontend :5500 ->
backend :8001, desktop 1280 + phone 390): GET /memory and
/models/ollama answered 200 but the page could read only
content-type/content-length — X-Sangam-Total, X-Sangam-Has-More
and X-Sangam-Ollama-Reachable were invisible, while ETag and
X-Sangam-Incomplete-Providers (already exposed) read fine. The
same audit found X-Sangam-Pages/Size-Before/Size-After/
Under-Target (PDF/photo facts) and X-Sangam-Undo-Entry
(file-delete Undo) read by the frontend but never exposed, so
cross-origin those facts/Undo silently vanished.

Plain errors: the backend deliberately keeps a machine code in
``detail`` (device_revoked, totp_required, …) with the plain
sentence in ``error.message``, but plainApiMessage returned the
code verbatim and the central paths never threaded the envelope
message — chat/model/provider failures could show a raw code.
Model download/serve/benchmark also preferred ``error.detail``
over the already-plain ``error.message``.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

os.environ.setdefault("TEST_MODE", "1")
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(ROOT / "mainfiles"))

FRONTEND = ROOT / "mainfiles/frontend"
# CORS-safelisted response headers need no expose entry.
_SAFELISTED = {
    "cache-control", "content-language", "content-length",
    "content-type", "expires", "last-modified", "pragma",
}
# Never expose these, however the frontend evolves.
_SENSITIVE = {
    "set-cookie", "authorization", "x-csrf-token",
    "x-sangam-signature", "x-request-id", "x-process-time",
}


def _frontend_read_headers() -> set[str]:
    read: set[str] = set()
    for path in FRONTEND.rglob("*"):
        if path.suffix not in (".js", ".html"):
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        for match in re.finditer(
                r"\.headers\??\.get\??\.?\(?\s*['\"]([^'\"]+)['\"]",
                text):
            read.add(match.group(1).lower())
    return read


def _expose_headers() -> set[str]:
    from backend.main import create_app
    from fastapi.middleware.cors import CORSMiddleware

    app = create_app()
    for entry in app.user_middleware:
        if entry.cls is CORSMiddleware:
            return {str(h).lower()
                    for h in entry.kwargs.get("expose_headers") or []}
    raise AssertionError("CORS middleware not found")


def test_every_frontend_read_header_is_cors_readable():
    read = _frontend_read_headers()
    assert read, "audit found no headers.get reads — audit is broken"
    exposed = _expose_headers()
    missing = read - _SAFELISTED - exposed
    assert not missing, (
        f"frontend reads {sorted(missing)} but CORS does not "
        "expose them; cross-origin they read as null")


def test_no_sensitive_header_is_cors_exposed():
    exposed = _expose_headers()
    assert "*" not in exposed
    assert not (exposed & _SENSITIVE), exposed & _SENSITIVE


def test_cross_origin_response_carries_the_expose_list():
    from backend.main import create_app
    from fastapi.testclient import TestClient

    client = TestClient(create_app(), raise_server_exceptions=False)
    # A DB-free route: without lifespan there are no tables, and
    # the CORS header is what is under test, not the status.
    response = client.get(
        "/api/round-v-b-no-such-route",
        headers={"Origin": "http://localhost:5500"})
    assert response.status_code == 404, response.text
    exposed = response.headers["access-control-expose-headers"].lower()
    for name in (
            "x-sangam-pages", "x-sangam-size-before",
            "x-sangam-size-after", "x-sangam-under-target",
            "x-sangam-total", "x-sangam-has-more",
            "x-sangam-ollama-reachable", "x-sangam-undo-entry",
            "etag", "content-disposition"):
        assert name in exposed, name
    for name in _SENSITIVE:
        assert name not in exposed, name


@pytest.mark.skipif(shutil.which("node") is None,
                    reason="node not available")
def test_plain_api_message_never_shows_a_raw_code():
    http_js = FRONTEND / "js/shared/http.js"
    script = r"""
import assert from 'node:assert/strict';
const { plainApiMessage } = await import(process.argv[1]);

// Machine code + envelope plain sentence: the sentence wins.
assert.equal(
  plainApiMessage(401, 'device_revoked', '', null,
    'This device was revoked on the laptop — pair again.'),
  'This device was revoked on the laptop — pair again.');
assert.equal(
  plainApiMessage(401, 'totp_required', '', null,
    'Enter the 6-digit code from your authenticator app.'),
  'Enter the 6-digit code from your authenticator app.');
// Machine code alone: plain status sentence, never the code.
for (const [status, code] of [[401, 'token_revoked'],
    [403, 'pairing_denied'], [400, 'auth_invalid'],
    [429, 'rate_limited'], [404, 'model_not_found'],
    [503, 'provider_unavailable']]) {
  const message = plainApiMessage(status, code, '');
  assert.ok(!message.includes(code), message);
  assert.ok(message.endsWith('.'), message);
}
// An envelope that is itself a code is not trusted either.
assert.ok(!plainApiMessage(401, 'device_revoked', '', null,
  'device_revoked').includes('device_revoked'));
// Authored plain guidance still wins exactly.
assert.equal(
  plainApiMessage(422, 'Choose a smaller file and try again.', ''),
  'Choose a smaller file and try again.');
assert.equal(
  plainApiMessage(400, 'That model is not available there.', ''),
  'That model is not available there.');
console.log('plain-ok');
"""
    # Node cannot import a bare path; pass a file URL.
    result = subprocess.run(
        ["node", "--input-type=module", "-e", script,
         http_js.as_uri()],
        capture_output=True, text=True, timeout=60, check=False)
    assert result.returncode == 0, result.stderr
    assert "plain-ok" in result.stdout


def test_central_paths_thread_the_envelope_message():
    http_js = (FRONTEND / "js/shared/http.js").read_text(
        encoding="utf-8")
    # handleResponse and the chat-stream path both pass it on.
    assert http_js.count("envelopeMessage") >= 6
    assert "body.error?.message" in http_js
    assert "err.error?.message" in http_js


def test_model_errors_show_plain_message_not_raw_detail():
    fit_js = (FRONTEND / "js/features/create/fit.js").read_text(
        encoding="utf-8")
    assert "typeof error.detail === 'string'" not in fit_js
    life_js = (FRONTEND / "js/features/calendar/life.js").read_text(
        encoding="utf-8")
    assert "plainApiMessage(" in life_js
    assert "data.detail !== 'Request validation failed'" not in life_js
    chat_js = (FRONTEND / "js/features/chat/chat.js").read_text(
        encoding="utf-8")
    # A bare code from a provider stream is neither the guidance
    # nor the expandable detail in the chat error panel.
    assert "const codeOnly" in chat_js
    assert "!codeOnly" in chat_js
