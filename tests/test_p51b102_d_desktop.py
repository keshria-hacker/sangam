"""P51B102-D — phone QR pairing plain states from desktop/LAN.

Probed defects: (1) the desktop app always serves plain HTTP, yet
the TLS-required state told its owner to generate a certificate
and restart — a loop with no QR, and generating revoked every
paired device while encrypting nothing; loopback guidance said
start.bat/python start.py to a desktop-app owner. (2) On the
phone, the waiting screen replaced the form, so a pairing that
expired while waiting wrote its error to detached elements and
spun "Waiting for approval" forever; a Wi-Fi blip ended the
waiting state and Retry reloaded (losing a hand-typed code);
the unreachable ladder hardcoded sangam.local:8001 although the
desktop app may run on another port. (3) A certificate
fingerprint rode in the QR / QR card over plain HTTP, telling
the phone to compare a warning that can never appear.
"""
from __future__ import annotations

import asyncio
import os
import sys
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
                        f"sqlite+aiosqlite:///{tmp_path}/p51b102d.db")
    monkeypatch.delenv("SANGAM_BOUND_HOST", raising=False)
    monkeypatch.delenv("SANGAM_TLS", raising=False)
    monkeypatch.delenv("SANGAM_DESKTOP", raising=False)
    monkeypatch.setattr(lan_pairing, "LAN_MARKER_FILE", tmp_path / "lan-enabled")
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
    creds = {"username": "p51b102d_user", "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post(
        "/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def set_settings(client, h, **kw):
    cur = client.get("/api/user/settings", headers=h).json().get("settings", {})
    r = client.put("/api/user/settings",
                   json={"settings": {**cur, **kw}}, headers=h)
    assert r.status_code == 200, r.text
    lan_pairing.reset_lan_gate_cache()


def _lan_ready(monkeypatch, bound="0.0.0.0"):
    monkeypatch.setenv("SANGAM_BOUND_HOST", bound)
    monkeypatch.setattr(devices_routes, "lan_ipv4_addresses",
                        lambda: ["192.168.1.42"])
    monkeypatch.setattr(devices_routes, "lan_only_virtual", lambda: False)


def test_desktop_tls_required_names_dead_end_and_working_step(client, monkeypatch):
    monkeypatch.setenv("SANGAM_DESKTOP", "1")
    _lan_ready(monkeypatch)
    h = headers(client)
    set_settings(client, h, LAN_ENABLED=True, LAN_REQUIRE_TLS=True)
    lan = client.get("/api/devices/lan", headers=h).json()
    assert lan["state"] == "tls_required_not_serving"
    assert lan["desktop"] is True and lan["tls"] is False
    r = client.post("/api/devices/pairing/start",
                    json={"device_name": "Phone"}, headers=h)
    assert r.status_code == 409, r.text
    detail = r.json()["detail"]
    assert "desktop app" in detail
    assert "does not serve encrypted LAN" in detail
    assert "Turn off" in detail
    # The dead-end advice must not be given to a desktop owner.
    assert "Generate a certificate" not in detail
    assert "start.py" not in detail and "start.bat" not in detail


def test_non_desktop_tls_required_keeps_certificate_route(client, monkeypatch):
    _lan_ready(monkeypatch)
    h = headers(client)
    set_settings(client, h, LAN_ENABLED=True, LAN_REQUIRE_TLS=True)
    lan = client.get("/api/devices/lan", headers=h).json()
    assert lan["desktop"] is False
    r = client.post("/api/devices/pairing/start",
                    json={"device_name": "Phone"}, headers=h)
    assert r.status_code == 409, r.text
    assert "Generate a certificate" in r.json()["detail"]


def test_desktop_loopback_says_reopen_app_not_start_bat(client, monkeypatch):
    monkeypatch.setenv("SANGAM_DESKTOP", "1")
    _lan_ready(monkeypatch, bound="127.0.0.1")
    h = headers(client)
    set_settings(client, h, LAN_ENABLED=True)
    lan = client.get("/api/devices/lan", headers=h).json()
    assert lan["state"] == "loopback_only" and lan["desktop"] is True
    r = client.post("/api/devices/pairing/start",
                    json={"device_name": "Phone"}, headers=h)
    assert r.status_code == 409, r.text
    detail = r.json()["detail"]
    assert "Close the Sangam app" in detail
    assert "allow Sangam on" in detail
    assert "start.bat" not in detail and "allow Python" not in detail


def test_no_fingerprint_in_qr_over_plain_http(client, monkeypatch):
    monkeypatch.setenv("SANGAM_DESKTOP", "1")
    _lan_ready(monkeypatch)
    monkeypatch.setattr(
        devices_routes, "cert_info",
        lambda: {"exists": True, "fingerprint_sha256": "ab" * 32,
                 "created_at": None})
    h = headers(client)
    set_settings(client, h, LAN_ENABLED=True)
    r = client.post("/api/devices/pairing/start",
                    json={"device_name": "Phone"}, headers=h)
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["tls"] is False
    assert data["fingerprint"] == ""
    assert "&fp=" not in data["pair_url"]


def test_fingerprint_in_qr_when_tls_serving(client, monkeypatch):
    monkeypatch.setenv("SANGAM_TLS", "1")
    _lan_ready(monkeypatch)
    monkeypatch.setattr(
        devices_routes, "cert_info",
        lambda: {"exists": True, "fingerprint_sha256": "cd" * 32,
                 "created_at": None})
    h = headers(client)
    set_settings(client, h, LAN_ENABLED=True)
    r = client.post("/api/devices/pairing/start",
                    json={"device_name": "Phone"}, headers=h)
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["pair_url"].startswith("https://192.168.1.42:8001/pair#s=")
    assert "&fp=" + "cd" * 6 in data["pair_url"]


def _read(rel):
    return (_ROOT / rel).read_text(encoding="utf-8")


def test_devices_page_desktop_plain_states():
    js = _read("mainfiles/frontend/js/features/settings/devices.js")
    assert "lanData.desktop" in js
    # TLS-required card: desktop gets no generate-certificate button.
    assert "desktopApp ? ''" in js
    assert "generating a " in js and "will not change that" in js
    # Cert block on desktop explains and offers no trap button:
    # the desktop branch returns before the button is created.
    cert = js.split("function renderCert(info) {", 1)[1]
    assert cert.index("if (desktopApp)") < cert.index("createElement('button')")
    assert "would not encrypt phone pairing" in cert
    # Fingerprint line only when TLS is serving.
    assert "${data.tls ? `<p" in js
    # Loopback/firewall wording follows the app actually in use.
    assert "Close the Sangam app completely" in js
    assert "desktopApp ? 'Sangam' : 'Python'" in js


def test_pair_page_terminal_states_replace_waiting():
    js = _read("mainfiles/frontend/js/features/auth/pair.js")
    assert "function showPairingFinished" in js
    assert "function showWaiting" in js
    poll = js.split("async function pollClaim", 1)[1].split(
        "connectBtn.addEventListener", 1)[0]
    # Expired/used, denied and rate-limited all land on the visible
    # finished screen — never the detached form error element.
    assert poll.count("showPairingFinished(") >= 3
    assert "showError(" not in poll
    assert "connectBtn.disabled = false" not in poll
    # A dropped connection retries in place, then Retry resumes the
    # same pairing instead of reloading the page.
    assert "retrying…" in poll
    assert "showUnreachable(() =>" in poll
    # Fallback address carries this page's real port.
    assert "sangam.local:8001" not in js
    assert "window.location.port" in js


def test_schema_tls_description_warns_desktop():
    js = _read("mainfiles/frontend/js/shared/settings_schema.js")
    assert "desktop app does not serve encrypted LAN" in js
