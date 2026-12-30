"""FIX9-SEC (fix-and-perfect round 9, security): regression pins.

Defects found by the sweep and fixed here:
1. Notify-email SMTP STARTTLS used smtplib's default context
   (no hostname check, CERT_NONE), so a network attacker could
   present any certificate and capture the SMTP password; and a
   config with use_tls off sent that password in plaintext to a
   non-loopback host.
2. An admin-lite PAT could mutate credential-bearing configuration
   (gateway endpoint/key, mailbox accounts, notify channels,
   telemetry, automation integrations, CalDAV accounts) — changing
   only the destination while the stored secret is preserved sends
   the owner's secret to an attacker-chosen server on test/sync.
3. Backup folders (full DB snapshot incl. password hash and
   encrypted provider keys) were created with default umask
   permissions, readable by other local accounts.
4. The session token was stored in JS-readable localStorage even on
   same-origin installs, where the HttpOnly cookie already carries
   the session — negating HttpOnly against any XSS. It is now kept
   only for the split-origin dev layout.

SAFETY: synthetic secrets only; no network (fake SMTP), tmp_path DB.
"""
from __future__ import annotations

import os
import re
import sqlite3
import ssl
import stat
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"

import pytest  # noqa: E402

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


# ---------------------------------------------------------------------------
# 1. Notify-email SMTP: verified STARTTLS, no plaintext secret off-loopback
# ---------------------------------------------------------------------------

class _FakeSMTP:
    instances: list[_FakeSMTP] = []

    def __init__(self, host, port, timeout=None):  # noqa: ARG002
        self.host = host
        self.port = port
        self.starttls_context = "not-called"
        self.login_args = None
        self.sent = False
        _FakeSMTP.instances.append(self)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def starttls(self, context=None):
        self.starttls_context = context

    def login(self, username, secret):
        self.login_args = (username, secret)

    def send_message(self, msg):  # noqa: ARG002
        self.sent = True


def _smtp_send(monkeypatch, config, secret="synthetic-smtp-secret"):
    import smtplib

    from backend.notify_channels import _smtp_send_default

    _FakeSMTP.instances.clear()
    monkeypatch.setattr(smtplib, "SMTP", _FakeSMTP)
    _smtp_send_default(config, secret, "owner@example.invalid",
                       "Title", "Body")
    assert _FakeSMTP.instances, "SMTP was never opened"
    return _FakeSMTP.instances[0]


def test_smtp_starttls_verifies_certificate(monkeypatch):
    fake = _smtp_send(monkeypatch, {
        "host": "smtp.example.invalid", "port": 587,
        "from": "owner@example.invalid", "use_tls": True,
    })
    ctx = fake.starttls_context
    assert ctx is not None and ctx != "not-called", (
        "starttls() without a context uses CERT_NONE in smtplib")
    assert ctx.check_hostname is True
    assert ctx.verify_mode == ssl.CERT_REQUIRED
    assert fake.login_args is not None
    assert fake.sent


def test_smtp_plaintext_secret_refused_off_loopback(monkeypatch):
    import smtplib

    from backend.notify_channels import _smtp_send_default

    _FakeSMTP.instances.clear()
    monkeypatch.setattr(smtplib, "SMTP", _FakeSMTP)
    with pytest.raises(ValueError, match="(?i)tls|plaintext|encrypt"):
        _smtp_send_default(
            {"host": "smtp.example.invalid", "port": 25,
             "from": "owner@example.invalid", "use_tls": False},
            "synthetic-smtp-secret", "owner@example.invalid",
            "Title", "Body")
    # Refused before any connection/login could leak the secret.
    assert _FakeSMTP.instances == []


def test_smtp_plaintext_loopback_relay_still_works(monkeypatch):
    fake = _smtp_send(monkeypatch, {
        "host": "127.0.0.1", "port": 25,
        "from": "owner@example.invalid", "use_tls": False,
    })
    assert fake.starttls_context == "not-called"
    assert fake.sent


def test_smtp_plaintext_no_secret_still_works(monkeypatch):
    fake = _smtp_send(monkeypatch, {
        "host": "relay.example.invalid", "port": 25,
        "from": "owner@example.invalid", "use_tls": False,
    }, secret="")
    assert fake.login_args is None
    assert fake.sent


# ---------------------------------------------------------------------------
# 2. PAT admin-lite cannot mutate credential-bearing configuration
# ---------------------------------------------------------------------------

def test_pat_admin_lite_blocked_from_credential_config():
    from backend.account_security import pat_allows

    blocked = [
        ("POST", "/api/gateway/config"),
        ("POST", "/api/gateway/sync"),
        ("POST", "/api/email/accounts"),
        ("PUT", "/api/email/accounts/abc123"),
        ("DELETE", "/api/email/accounts/abc123"),
        ("POST", "/api/email/accounts/abc123/test"),
        ("POST", "/api/email/accounts/abc123/sync"),
        ("PUT", "/api/notifications/channels/email"),
        ("DELETE", "/api/notifications/channels/ntfy"),
        ("POST", "/api/notifications/channels/email/test"),
        ("PUT", "/api/notifications/gotify"),
        ("DELETE", "/api/notifications/gotify"),
        ("POST", "/api/notifications/gotify/test"),
        ("PUT", "/api/telemetry/config"),
        ("POST", "/api/telemetry/export"),
        ("POST", "/api/automation-integrations"),
        ("PUT", "/api/automation-integrations/intg-abc"),
        ("DELETE", "/api/automation-integrations/intg-abc"),
        ("POST", "/api/automation-integrations/intg-abc/test"),
        ("POST", "/api/caldav/accounts"),
        ("DELETE", "/api/caldav/accounts/abc123"),
        ("POST", "/api/caldav/accounts/abc123/sync"),
    ]
    for method, path in blocked:
        assert not pat_allows(["admin-lite"], method, path), (
            f"admin-lite PAT must not {method} {path}")
        # The /api/v1 alias spelling must not bypass the block.
        alias = path.replace("/api/", "/api/v1/", 1)
        assert not pat_allows(["admin-lite"], method, alias), (
            f"admin-lite PAT must not {method} {alias}")


def test_pat_admin_lite_ordinary_writes_still_allowed():
    from backend.account_security import pat_allows

    allowed = [
        ("POST", "/api/chats"),
        ("POST", "/api/notify"),
        ("POST", "/api/workflows"),
        ("GET", "/api/email/accounts"),
        ("GET", "/api/gateway/config"),
        ("GET", "/api/notifications/channels"),
        ("GET", "/api/telemetry/config"),
    ]
    for method, path in allowed:
        assert pat_allows(["admin-lite"], method, path), (
            f"admin-lite PAT should still {method} {path}")


# ---------------------------------------------------------------------------
# 3. Backup folder is owner-only
# ---------------------------------------------------------------------------

@pytest.mark.skipif(os.name != "posix", reason="POSIX modes only")
def test_backup_folder_owner_only(tmp_path):
    from backend.backup_jobs import create_backup

    db = tmp_path / "src.db"
    conn = sqlite3.connect(db)
    conn.execute("CREATE TABLE t (id INTEGER)")
    conn.execute("INSERT INTO t VALUES (1)")
    conn.commit()
    conn.close()

    result = create_backup(destination=tmp_path / "backups",
                           retention=7, verify=True, db_path=db,
                           chroma_dir=tmp_path / "no-chroma")
    assert result["ok"], result
    folder = Path(result["path"])
    mode = stat.S_IMODE(folder.stat().st_mode)
    assert mode & 0o077 == 0, (
        f"backup folder mode {oct(mode)} is readable beyond the owner")
    snap_mode = stat.S_IMODE((folder / "sangam.db").stat().st_mode)
    assert snap_mode & 0o077 == 0, (
        f"snapshot mode {oct(snap_mode)} is readable beyond the owner")


# ---------------------------------------------------------------------------
# 4. Session token stays out of localStorage on same-origin installs
#    (source pins: no JS harness covers auth/http in this suite)
# ---------------------------------------------------------------------------

def _js(rel: str) -> str:
    return (_ROOT / "mainfiles" / "frontend" / "js" / rel).read_text(
        encoding="utf-8")


def test_http_js_token_only_for_cross_origin_api():
    http = _js("shared/http.js")
    assert "apiIsCrossOrigin" in http
    # getAuthToken must not hand back a stored token same-origin.
    assert re.search(
        r"function getAuthToken\(\) \{\s*"
        r"if \(!apiIsCrossOrigin\(\)\) return null;", http)


def test_auth_js_stores_token_only_cross_origin_and_purges():
    auth = _js("features/auth/auth.js")
    assert "apiIsCrossOrigin" in auth
    # Login/register: store only when cross-origin, else remove.
    assert re.search(
        r"if \(apiIsCrossOrigin\(\)\)\s*\{?\s*"
        r"localStorage\.setItem\(STORAGE_KEYS\.ACCESS_TOKEN",
        auth)
    # Boot probe must not send/purge-check a same-origin stored token:
    # the purge happens before the status probe.
    purge = auth.find("if (!apiIsCrossOrigin())")
    probe = auth.find("fetchAuthProbe('/auth/status'")
    assert purge != -1 and probe != -1 and purge < probe


def test_appearance_version_check_works_cookie_only():
    appearance = _js("features/settings/appearance.js")
    # Signed-in gate must accept the CSRF cookie (cookie-only session),
    # not require a stored token.
    assert "sangam_csrf=" in appearance


# ---------------------------------------------------------------------------
# 5. Secret-fixture scrub pin: the two push-blocking literal classes
#    must not return to the scrubbed test file. Patterns are built
#    from fragments so this file does not contain them either.
# ---------------------------------------------------------------------------

def test_no_push_blocking_secret_literals_in_fix3_fixtures():
    text = (_ROOT / "tests" / "test_fix3_reliability.py").read_text(
        encoding="utf-8")
    stripe = re.compile("sk" + r"_(?:live|test)_[A-Za-z0-9]{16,}")
    pem = "-----BEGIN " + "(?:RSA |EC |OPENSSH )?PRIVATE KEY-----"
    assert not stripe.search(text)
    assert not re.search(pem, text)
