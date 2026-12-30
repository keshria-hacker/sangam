"""P51B117-D — QR/phone pairing expiry, Wi-Fi and TLS plain states.

Probed defects (probe before the fix, /tmp/s117d):

- Approval did not bind: re-presenting the secret after the host
  approved "Alice phone" renamed the pairing to "Mallory phone"
  and the claim minted the device token under the new name.
- Approve/deny of an expired pairing said "(status: expired).
  The phone must present the QR/code first" — jargon plus a next
  step that cannot work on a dead code. (Wording also avoids
  "pairing code expired", which the error redactor eats.)
- cert_info collapsed damaged into "missing" and expired into
  healthy, with no expiry date or certificate addresses: the
  Devices page told the owner to restart to serve TLS with an
  expired certificate, which can never work.
- The same Wi-Fi address reported by a virtual adapter first and
  the real adapter second was demoted / declared virtual-only,
  so no QR was shown although the phone could reach it; short
  adapter tokens matched as substrings ("tun" in "Fortune").
- On the phone, polling-too-fast, a restarting laptop (5xx),
  phone-linking-off and TLS-required all read as "code expired
  or already used"; a failed first request reloaded the page and
  lost a hand-typed code; the waiting screen implied a fresh
  5 minutes and kept the secret in the address bar; the
  fingerprint note said "ends" for what is the first 12 chars.
- On the laptop, a cached QR already claimed/denied in another
  tab stayed up on an unchanged poll, an expired paired device
  still counted as linked with a Revoke button, and the TLS QR
  card said "none yet — generate" when the fingerprint simply
  could not be read.
"""
from __future__ import annotations

import asyncio
import ipaddress
import os
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

import pytest  # noqa: E402
from backend import lan_pairing  # noqa: E402
from backend.api_routes import devices_routes  # noqa: E402
from backend.config import settings  # noqa: E402
from backend.database import Base, get_engine, reset_engine_for_testing  # noqa: E402
from backend.main import create_app  # noqa: E402
from backend.ratelimit_redis import reset_rate_limit_store_for_testing  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/p51b117d.db")
    for var in ("SANGAM_BOUND_HOST", "SANGAM_TLS", "SANGAM_DESKTOP"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setattr(lan_pairing, "LAN_MARKER_FILE",
                        tmp_path / "lan-enabled")
    reset_engine_for_testing()
    reset_rate_limit_store_for_testing()
    lan_pairing.PAIRINGS.clear()
    lan_pairing.reset_lan_gate_cache()

    async def _create_all():
        async with get_engine().begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def headers(client):
    creds = {"username": "p51b117d_user", "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post(
        "/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def lan_ready(client, monkeypatch):
    monkeypatch.setenv("SANGAM_BOUND_HOST", "0.0.0.0")
    monkeypatch.setattr(devices_routes, "lan_ipv4_addresses",
                        lambda: ["192.168.1.42"])
    monkeypatch.setattr(devices_routes, "lan_only_virtual", lambda: False)
    h = headers(client)
    cur = client.get("/api/user/settings", headers=h).json().get(
        "settings", {})
    r = client.put("/api/user/settings",
                   json={"settings": {**cur, "LAN_ENABLED": True}},
                   headers=h)
    assert r.status_code == 200, r.text
    lan_pairing.reset_lan_gate_cache()
    return h


def start(client, h, name="Phone"):
    r = client.post("/api/devices/pairing/start",
                    json={"device_name": name}, headers=h)
    assert r.status_code == 200, r.text
    return r.json()


def secret_of(data):
    return data["pair_url"].split("#s=")[1].split("&")[0]


def test_approved_identity_is_frozen_and_expiry_is_reported(
        client, monkeypatch):
    h = lan_ready(client, monkeypatch)
    data = start(client, h)
    secret = secret_of(data)
    r = client.post("/api/devices/pairing/request",
                    json={"secret": secret,
                          "device_name": "Alice phone"})
    assert r.status_code == 200, r.text
    assert r.json()["expires_at"] == data["expires_at"]
    pid = data["pairing_id"]
    r = client.post(f"/api/devices/pairing/{pid}/approve",
                    json={}, headers=h)
    assert r.status_code == 200, r.text
    # Re-presentation after approval must not rename the device
    # the host approved.
    r = client.post("/api/devices/pairing/request",
                    json={"secret": secret,
                          "device_name": "Mallory phone"})
    assert r.status_code == 200, r.text
    assert r.json()["expires_at"] == data["expires_at"]
    rows = client.get("/api/devices/pairing", headers=h).json()["pairings"]
    assert rows[0]["device_name"] == "Alice phone"
    r = client.post("/api/devices/pairing/claim",
                    json={"pairing_id": pid, "secret": secret,
                          "device_name": "Mallory phone"})
    assert r.status_code == 200, r.text
    assert r.json()["device_name"] == "Alice phone"
    client.cookies.clear()
    # Waiting claim also reports the real expiry.
    data2 = start(client, h, "Second")
    r = client.post("/api/devices/pairing/claim",
                    json={"secret": secret_of(data2),
                          "device_name": "Second phone"})
    assert r.status_code == 202, r.text
    assert r.json()["expires_at"] == data2["expires_at"]


def test_approve_deny_terminal_states_are_plain(client, monkeypatch):
    h = lan_ready(client, monkeypatch)
    data = start(client, h)
    pid = data["pairing_id"]
    r = client.post(f"/api/devices/pairing/{pid}/approve",
                    json={}, headers=h)
    assert r.status_code == 409
    assert "has not scanned" in r.json()["detail"]
    assert "status:" not in r.json()["detail"]
    pairing = lan_pairing.PAIRINGS[pid]
    pairing.expires_at = datetime.now(UTC) - timedelta(seconds=1)
    for action in ("approve", "deny"):
        r = client.post(f"/api/devices/pairing/{pid}/{action}",
                        json={}, headers=h)
        assert r.status_code == 409, r.text
        detail = r.json()["detail"]
        assert "expired" in detail and "fresh QR" in detail, detail
        assert "status:" not in detail and "[REDACTED]" not in detail
        assert "must present" not in detail


def _write_cert(tmp_path, monkeypatch, *, not_before, not_after,
                san_ip="192.168.1.42", key_file=True):
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import NameOID

    monkeypatch.setattr(lan_pairing, "CERT_DIR", tmp_path)
    monkeypatch.setattr(lan_pairing, "CERT_FILE", tmp_path / "cert.pem")
    monkeypatch.setattr(lan_pairing, "KEY_FILE", tmp_path / "key.pem")
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME,
                                         "sangam-lan")])
    cert = (x509.CertificateBuilder().subject_name(name)
            .issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(not_before).not_valid_after(not_after)
            .add_extension(x509.SubjectAlternativeName(
                [x509.IPAddress(ipaddress.ip_address(san_ip))]),
                critical=False)
            .sign(key, hashes.SHA256()))
    (tmp_path / "cert.pem").write_bytes(
        cert.public_bytes(serialization.Encoding.PEM))
    if key_file:
        (tmp_path / "key.pem").write_bytes(key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.TraditionalOpenSSL,
            serialization.NoEncryption()))
    return cert


def test_cert_info_distinguishes_missing_damaged_expired_valid(
        tmp_path, monkeypatch):
    monkeypatch.setattr(lan_pairing, "CERT_DIR", tmp_path)
    monkeypatch.setattr(lan_pairing, "CERT_FILE", tmp_path / "cert.pem")
    monkeypatch.setattr(lan_pairing, "KEY_FILE", tmp_path / "key.pem")
    info = lan_pairing.cert_info()
    assert info["state"] == "missing" and info["exists"] is False
    (tmp_path / "cert.pem").write_text("not a certificate", encoding="utf-8")
    info = lan_pairing.cert_info()
    assert info["state"] == "damaged" and info["exists"] is False

    now = datetime.now(UTC)
    _write_cert(tmp_path, monkeypatch,
                not_before=now - timedelta(days=400),
                not_after=now - timedelta(days=1),
                san_ip="192.168.1.99")
    info = lan_pairing.cert_info()
    assert info["state"] == "expired" and info["exists"] is True
    assert info["expires_at"] < now.isoformat()
    assert info["addresses"] == ["192.168.1.99"]
    assert info["fingerprint_sha256"]

    _write_cert(tmp_path, monkeypatch,
                not_before=now - timedelta(days=1),
                not_after=now + timedelta(days=364))
    info = lan_pairing.cert_info()
    assert info["state"] == "valid"
    assert info["addresses"] == ["192.168.1.42"]

    _write_cert(tmp_path, monkeypatch,
                not_before=now - timedelta(days=1),
                not_after=now + timedelta(days=364), key_file=False)
    (tmp_path / "key.pem").unlink(missing_ok=True)
    assert lan_pairing.cert_info()["state"] == "key_missing"


def test_tls_qr_warns_on_expired_cert_and_address_change(
        client, monkeypatch):
    h = lan_ready(client, monkeypatch)
    monkeypatch.setenv("SANGAM_TLS", "1")
    base = {"exists": True, "fingerprint_sha256": "ab" * 32,
            "created_at": None, "expires_at": None,
            "addresses": ["192.168.1.42"], "state": "expired"}
    monkeypatch.setattr(devices_routes, "cert_info", lambda: dict(base))
    data = start(client, h)
    assert "certificate has expired" in data["tls_warning"]
    assert data["fingerprint"] == "ab" * 32

    base.update(state="valid", addresses=["192.168.1.99"])
    data = start(client, h, "Second")
    assert "Wi-Fi address changed" in data["tls_warning"]

    base.update(addresses=["192.168.1.42"])
    data = start(client, h, "Third")
    assert data["tls_warning"] == ""


def test_same_address_real_adapter_beats_virtual_report():
    candidates = [("192.168.1.42", "VirtualBox Host-Only Network", False),
                  ("192.168.1.42", "Wi-Fi", False)]
    assert lan_pairing.only_virtual_lan_addresses(candidates) is False
    ranked = lan_pairing.rank_lan_addresses(
        candidates + [("192.168.1.10", "Ethernet", False)])
    # Both real now: the shared address is not demoted to last
    # behind a virtual penalty (plain address order decides).
    assert ranked == ["192.168.1.10", "192.168.1.42"]
    # Short-token substrings must not misread real names.
    assert lan_pairing._adapter_kind("Fortune Ethernet") == "real"
    assert lan_pairing._adapter_kind("FortiGate VPN") == "virtual"
    assert lan_pairing._adapter_kind("tun0") == "virtual"
    assert lan_pairing._adapter_kind("utun3") == "virtual"
    assert lan_pairing._adapter_kind("eth0") == "real"
    assert lan_pairing._adapter_kind("vEthernet (WSL)") == "virtual"
    # Unnamed beside virtual still counts virtual (P29 pin).
    assert lan_pairing.only_virtual_lan_addresses([
        ("192.168.56.1", None, False),
        ("192.168.56.1", "VirtualBox Host-Only Network", False),
    ]) is True


def test_phone_page_plain_states():
    js = (_ROOT / "mainfiles/frontend/js/features/auth/pair.js"
          ).read_text(encoding="utf-8")
    assert "fingerprint starts" in js
    assert "fingerprint ends" not in js
    assert "Approve on the laptop within" in js
    assert "data-pair-expiry" in js
    assert "stripSecret" in js
    # Polling-too-fast / 5xx / LAN-off / TLS-required are not expiry.
    assert "polling too fast" in js
    assert "Checking too often" in js
    assert "result.status >= 500" in js
    assert "Phone linking was turned off" in js
    assert "requires an encrypted connection" in js
    # First-request network failure keeps the typed code.
    assert "Cannot reach the laptop. Check this phone is on the same Wi-Fi" in js
    assert "Codes last 5 minutes from when they are shown" in js


def test_devices_page_plain_states():
    js = (_ROOT / "mainfiles/frontend/js/features/settings/devices.js"
          ).read_text(encoding="utf-8")
    assert "This certificate expired" in js
    assert "damaged or cannot be read" in js
    assert "Wi-Fi address changed since this certificate was made" in js
    assert "Valid until" in js
    assert "access expired" in js and "pair again to use this device" in js
    assert "syncQrLiveState(lastPairingsList)" in js
    assert "data.tls_warning" in js
    assert "none yet — generate a certificate below" not in js
    assert 'maxlength="200"' in js
    assert "defeated only when encrypted LAN (TLS) is actually serving" in js
