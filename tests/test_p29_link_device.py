"""P29-LINK-DEVICE: "I can't see any QR code in phone link device
setting" (Abhishek laptop, 2026-12-15 21:47 IST, defect #2).

P23 made dead QRs impossible, but the screen then had no QR-shaped
place at all in most states: the pair form was hidden unless LAN was
on AND reachable, the QR only appeared after a button click far down
a long page, problem banners had no button next to them, and turning
LAN mode on in-page never un-hid the form (reachability was captured
once at render — a stale closure). Virtual-adapter-only machines
still got a QR encoding an address a Wi-Fi phone cannot reach.

Pins: a "Link your phone" card at the top of the section in EVERY
state (QR auto-shown when provably reachable; otherwise plain words
+ one next-step button right there), in-page LAN enable that works
end to end, re-check after restart/Wi-Fi fix, expired-QR and
phone-linked states with a fresh-QR button, and virtual-only as a
named problem (409, no dead QR).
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

# ---------------------------------------------------------------------------
# Virtual-adapter-only detection (simulated Windows lists)
# ---------------------------------------------------------------------------

def test_only_virtual_true_for_virtual_only_machine():
    assert lan_pairing.only_virtual_lan_addresses([
        ("192.168.56.1", "VirtualBox Host-Only Network", False),
        ("172.25.160.1", "vEthernet (WSL)", False),
        ("127.0.0.1", "Loopback Pseudo-Interface 1", False),
    ]) is True
    assert lan_pairing.only_virtual_lan_addresses([
        ("100.101.0.1", "Tailscale", True),
    ]) is True


def test_only_virtual_false_when_real_or_unknown_adapter_exists():
    # A real Wi-Fi address anywhere means pairing can work.
    assert lan_pairing.only_virtual_lan_addresses([
        ("192.168.56.1", "VirtualBox Host-Only Network", False),
        ("192.168.1.42", "Wi-Fi", True),
    ]) is False
    # Unknown adapter (no psutil): never guessed as virtual.
    assert lan_pairing.only_virtual_lan_addresses([
        ("192.168.1.42", None, True),
    ]) is False
    # Same IP seen unnamed (hostname) and named virtual: the name wins.
    assert lan_pairing.only_virtual_lan_addresses([
        ("192.168.56.1", None, False),
        ("192.168.56.1", "VirtualBox Host-Only Network", False),
    ]) is True
    # Nothing usable at all is no_lan_address, not virtual_only.
    assert lan_pairing.only_virtual_lan_addresses([]) is False
    assert lan_pairing.only_virtual_lan_addresses([
        ("169.254.1.1", "Wi-Fi", False),
    ]) is False


# ---------------------------------------------------------------------------
# Route level: virtual-only is a named problem, enable-LAN end to end
# ---------------------------------------------------------------------------

@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/p29link.db")
    monkeypatch.delenv("SANGAM_BOUND_HOST", raising=False)
    monkeypatch.delenv("SANGAM_TLS", raising=False)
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
    creds = {"username": "p29link_user", "password": "StrongPass123!"}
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


def test_pairing_blocked_when_only_virtual_adapter(client, monkeypatch):
    monkeypatch.setattr(devices_routes, "lan_ipv4_addresses",
                        lambda: ["192.168.56.1"])
    monkeypatch.setattr(devices_routes, "lan_only_virtual", lambda: True)
    h = headers(client)
    set_settings(client, h, LAN_ENABLED=True)
    r = client.post("/api/devices/pairing/start",
                    json={"device_name": "Phone"}, headers=h)
    assert r.status_code == 409, r.text
    detail = r.json()["detail"]
    assert "virtual" in detail.lower()
    assert "Wi-Fi" in detail
    lan = client.get("/api/devices/lan", headers=h).json()
    assert lan["state"] == "virtual_only" and lan["reachable"] is False
    assert lan["problem"] == "virtual_only"


def test_enable_lan_then_reachable_bind_shows_qr_end_to_end(client, monkeypatch):
    # The exact in-page flow: LAN off (no QR possible) -> turn LAN on
    # (settings PUT, marker written) -> server already listening on
    # Wi-Fi (0.0.0.0) -> state reachable and pairing start issues a QR
    # with the exact URL. No restart needed in this bind state.
    monkeypatch.setenv("SANGAM_BOUND_HOST", "0.0.0.0")
    monkeypatch.setattr(devices_routes, "lan_ipv4_addresses",
                        lambda: ["192.168.1.42"])
    monkeypatch.setattr(devices_routes, "lan_only_virtual", lambda: False)
    h = headers(client)
    lan = client.get("/api/devices/lan", headers=h).json()
    assert lan["state"] == "off" and lan["reachable"] is False
    r = client.post("/api/devices/pairing/start",
                    json={"device_name": "Phone"}, headers=h)
    assert r.status_code == 403, r.text
    set_settings(client, h, LAN_ENABLED=True)
    lan = client.get("/api/devices/lan", headers=h).json()
    assert lan["state"] == "reachable" and lan["reachable"] is True
    r = client.post("/api/devices/pairing/start",
                    json={"device_name": "Phone"}, headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["pair_url"].startswith("http://192.168.1.42:8001/pair#s=")


def test_enable_lan_loopback_bind_names_restart_not_blank(client, monkeypatch):
    # LAN on but this run only listens on the laptop: the state the
    # user most likely saw. It must name itself (never a blank QR
    # area) and the marker must be set so the usual restart fixes it.
    monkeypatch.setenv("SANGAM_BOUND_HOST", "127.0.0.1")
    monkeypatch.setattr(devices_routes, "lan_ipv4_addresses",
                        lambda: ["192.168.1.42"])
    monkeypatch.setattr(devices_routes, "lan_only_virtual", lambda: False)
    h = headers(client)
    set_settings(client, h, LAN_ENABLED=True)
    lan = client.get("/api/devices/lan", headers=h).json()
    assert lan["state"] == "loopback_only" and lan["reachable"] is False
    assert lan["problem"] == "loopback_only"


# ---------------------------------------------------------------------------
# Frontend: QR card in every state, one next step, no stale gating
# ---------------------------------------------------------------------------

def _devices_js() -> str:
    return (_ROOT / "mainfiles/frontend/js/features/settings/devices.js"
            ).read_text(encoding="utf-8")


def test_link_card_is_first_and_present_in_every_state():
    js = _devices_js()
    assert "Link your phone" in js
    assert "data-link-card" in js
    # The QR card comes before the address list / certificate detail,
    # not far down a long page.
    assert js.index("data-link-card") < js.index("Your LAN addresses")
    # Every blocked state renders inside the card with its own button.
    for marker in ("data-enable-lan", "data-link-recheck",
                   "data-disable-tls-requirement", "data-show-qr"):
        assert marker in js, marker
    for state in ("loopback_only", "no_lan_address", "virtual_only",
                  "tls_required_not_serving"):
        assert state in js, state


def test_qr_auto_shows_when_reachable_and_enable_works_in_page():
    js = _devices_js()
    # Auto-show only when provably reachable (known Wi-Fi bind), so an
    # unknown bind still asks for one explicit click.
    assert "lanState === 'reachable'" in js
    assert "startPairing" in js
    # Enabling LAN from the card writes the real setting and waits for
    # the server to confirm before re-rendering (end to end in-page).
    assert "applyLanSetting('LAN_ENABLED', true" in js
    assert "applyLanSetting('LAN_REQUIRE_TLS', false" in js
    assert "setSetting(key, value)" in js


def test_no_stale_reachability_gating():
    js = _devices_js()
    # The old closure captured reachability once at render: turning
    # LAN on in-page left the form hidden forever. The section must
    # re-read server state when the LAN settings change.
    assert "syncPairAvailability" not in js
    assert "sangam:settings-changed" in js
    assert "LAN_ENABLED" in js.split("sangam:settings-changed", 1)[1]


def test_expired_and_linked_states_have_next_step():
    js = _devices_js()
    assert "data-new-qr" in js            # expired QR -> fresh QR button
    assert "Phone linked" in js           # claimed -> success, not stale QR
    assert "data-link-error" in js        # start failure shown in-card
    # Exact URL under the QR + calm checklist stay (P23).
    assert "data.pair_url" in js
    assert "Phone page not opening?" in js
    assert "same Wi-Fi" in js
    assert "Private networks" in js


def test_only_virtual_true_for_benchmarking_fake_ip_range():
    # BB-FLOWS: 198.18.0.0/15 (VPN/proxy fake-IP) as the only address
    # was offered as a LAN address with a dead QR; it is never a home
    # Wi-Fi range, so it counts as virtual by range alone.
    assert lan_pairing.only_virtual_lan_addresses([
        ("198.19.0.2", "eth0", True),
    ]) is True
    assert lan_pairing.only_virtual_lan_addresses([
        ("198.19.0.2", "eth0", True),
        ("192.168.1.42", "Wi-Fi", False),
    ]) is False
    # Ranked last behind a real LAN address.
    assert lan_pairing.rank_lan_addresses([
        ("198.19.0.2", "eth0", True),
        ("192.168.1.42", "Wi-Fi", False),
    ])[0] == "192.168.1.42"
