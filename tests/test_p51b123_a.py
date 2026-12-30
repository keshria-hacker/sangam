"""P51B123-A — auth/session/rate-limit plain states.

Probed at base 73f413649: the pinned machine codes already
answered a plain envelope message (P51B107-A), but the rest of
the auth surface read verbatim in both ``detail`` and
``error.message`` — "Invalid CSRF token", "CSRF token required.
Include X-CSRF-Token header.", "Sign in is required", "Invalid
username or password", "Invalid authentication code", "Invalid
or expired state", "invalid or expired code", "Rate limit
exceeded. Please slow down.", lockouts saying "try again
later" with no wait named, and the key-permission refusal
echoing its scope list ("(scope: read).", "(scope: )." when
the stored scopes were unreadable). Shapes bypassing the
envelope were worse: an unknown Sangam key answered "Your
session has expired", the gateway appended "'chat' scope"
guidance to the echoed detail and named the
SANGAM_GATEWAY_RATE_PER_MIN env var in its 429, and the public
page/widget 429s named no wait / a budget the visitor cannot
act on. One exact-match root in ``http_error_body`` plus the
bypass sources; word-safe (missing == wrong CSRF proof,
invalid == expired == used code, no typed/scope echo) and
waits name the real 900 s / 60 s windows.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

_JARGON = ("CSRF", "X-CSRF", "Invalid", "invalid", "scope:",
           "Rate limit", "Polling", "token", "state", "widget",
           "SECRETXYZ", "SANGAM_")


def _body(status, message):
    from backend.contracts import http_error_body

    return http_error_body(status, message)


def _plain(status, message):
    body = _body(status, message)
    # detail and envelope message agree; a plain sentence.
    assert body["detail"] == body["error"]["message"], body
    assert body["detail"].endswith("."), body
    for word in _JARGON:
        assert word not in body["detail"], (word, body)
    return body["detail"]


def test_auth_fragments_become_plain_sentences():
    cases = [
        (401, "Sign in is required",
         "Please sign in to continue."),
        (401, "Invalid username or password",
         "That username or password is not right. Check both "
         "and try again."),
        (401, "Invalid authentication code",
         "That code is not right. Check the 6-digit code and "
         "try again."),
        (401, "Invalid password",
         "That password is not right. Check it and try again."),
        (400, "Invalid or expired reset token.",
         "That password reset code is not right or has "
         "expired. Ask for a new one and try again."),
        (403, "Invalid or expired download link",
         "That download link is not right or has expired. "
         "Open the file in Sangam and download it again."),
        (404, "invalid or expired code",
         "That pairing code is not right or has expired. "
         "Show a fresh QR code on the laptop and scan that "
         "one."),
        (404, "Raw original not found or expired",
         "That saved original could not be found. It may "
         "have expired."),
        (409, "This widget was revoked; create a new one.",
         "That chat box was turned off. Create a new one to "
         "use it again."),
    ]
    for status, message, expected in cases:
        assert _plain(status, message) == expected


def test_word_safe_states_read_identically():
    # Missing vs wrong CSRF proof: one sentence, no tell.
    assert _plain(403, "CSRF token required. Include "
                       "X-CSRF-Token header.") == \
        _plain(403, "Invalid CSRF token") == (
            "Sangam could not confirm this request came from "
            "you. Reload the page and try again.")
    # Connector sign-in link: invalid/expired vs mismatch.
    assert _plain(403, "Invalid or expired state") == \
        _plain(403, "State does not match connector")
    # Pinned machine codes keep exact detail + specific code
    # (revoked vs expired key/device, locked-out LAN, code
    # needed) with the plain envelope sentence from P51B107-A.
    for code, fragment in [
            ("token_revoked", "key has been revoked"),
            ("token_expired", "key has expired"),
            ("device_revoked", "revoked on the laptop"),
            ("device_expired", "access expired"),
            ("lan_disabled", "LAN access is off"),
            ("totp_required", "6-digit code")]:
        body = _body(401, code)
        assert body["detail"] == code
        assert body["error"]["code"] == code
        assert fragment in body["error"]["message"]
    # Already-plain authored states ride exactly.
    for status, message in [
            (401, "Your session has expired. Please sign in "
                  "again."),
            (423, "This chat is locked. Unlock it to make "
                  "changes."),
            (423, "This chat is locked. Unlock it to send "
                  "messages.")]:
        assert _body(status, message)["detail"] == message


def test_too_many_tries_name_the_real_wait():
    cases = [
        (429, "Too many failed login attempts. Please try "
              "again later.",
         "Too many sign-in tries just now. Wait up to 15 "
         "minutes, then try again."),
        (429, "Too many attempts. Please try again later.",
         "Too many tries just now. Wait up to 15 minutes, "
         "then try again."),
        (429, "Too many incorrect pairing codes. Try again "
              "later.",
         "Too many incorrect pairing codes just now. Wait "
         "up to 15 minutes, then try again."),
        (429, "Polling too fast. Try again in a minute.",
         "Checking too often just now. Wait a minute, then "
         "try again."),
        (429, "Rate limit exceeded. Please slow down.",
         "Too many requests just now. Wait a moment, then "
         "try again."),
        (429, "Too many concurrent generation requests "
              "(limit 2 per user / 8 total); retry shortly",
         "Sangam is already busy with other requests. Wait "
         "a few seconds, then try again."),
        (429, "Too many background turns queued for this "
              "chat (max 3).",
         "This chat already has as many waiting replies as "
         "it can take. Wait for one to finish, then try "
         "again."),
    ]
    for status, message, expected in cases:
        assert _plain(status, message) == expected


def test_key_permission_never_echoes_scopes():
    expected = (
        "This Sangam key does not have permission for that "
        "action. Create a key with the permission you need "
        "in Settings → Security → Your Sangam key.")
    for scopes in ("read", "", "SECRETXYZ"):
        assert _plain(
            403, "This API token does not have permission "
                 f"for that action (scope: {scopes}).",
        ) == expected
    # Dict-detail copy is rewritten too, neither field leaks.
    body = _body(403, {"code": "x",
                       "message": "Invalid CSRF token"})
    assert body["detail"]["message"] == \
        body["error"]["message"]
    assert "CSRF" not in body["detail"]["message"]


def test_bypass_shapes_are_plain_at_source():
    auth = (_ROOT / "mainfiles/backend/auth.py").read_text(encoding="utf-8")
    # Unknown/deleted-owner key: named as a key, not a session;
    # scope list no longer built into the detail; a reset for
    # a deleted account reads like invalid/expired/used.
    assert auth.count("That Sangam key could not be "
                      "recognised") == 2
    assert "(scope:" not in auth
    assert '"User not found."' not in auth
    gateway = (_ROOT / "mainfiles/backend/api_routes/"
               "gateway_v1_routes.py").read_text(encoding="utf-8")
    assert "SANGAM_GATEWAY_RATE_PER_MIN on the Sangam host" \
        not in gateway
    assert "'chat' scope" not in gateway
    assert "Too many requests with this Sangam key" in gateway
    assert gateway.count("does not have permission for "
                         "chat") == 2
    distribution = (_ROOT / "mainfiles/backend/api_routes/"
                    "distribution_routes.py").read_text(encoding="utf-8")
    assert '"Too many requests."' not in distribution
    assert "budget cannot be checked" not in distribution
    share = (_ROOT / "mainfiles/backend/api_routes/"
             "chat_share_routes.py").read_text(encoding="utf-8")
    assert "snapshot link is invalid" not in share
    assert share.count("shared-chat link is not right") == 3


def test_pairing_lockout_wait_preserved_in_structured_error():
    raw = "Too many incorrect pairing codes. Try again later."
    expected = _plain(429, raw)
    body = _body(429, {"code": "pairing_limit", "message": raw})
    assert "15 minutes" in expected
    assert body["detail"]["code"] == "pairing_limit"
    assert body["detail"]["message"] == expected
    assert body["error"]["message"] == expected
    assert body["error"]["details"]["message"] == expected
