"""P23-LINK-DEVICE: phone scans QR but page does not open (real report).

Pins the provable causes: QR must encode the real Wi-Fi address (never
loopback, never a virtual-adapter address when a real one exists),
pairing must not be offered when the server provably cannot be reached
(loopback bind / no LAN address / TLS required but not serving), and
turning LAN mode on must make the NEXT normal start listen on Wi-Fi
(marker file) so a Windows user never needs the --lan flag.
Windows adapter lists are simulated — no Windows machine here.
"""
from __future__ import annotations

import asyncio
import importlib.util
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
# Adapter ranking (simulated Windows lists)
# ---------------------------------------------------------------------------

def test_rank_prefers_real_wifi_over_virtual_and_apipa():
    # Typical Windows laptop: VirtualBox + Hyper-V/WSL + VMware + APIPA
    # all present; lexicographic sort (old behaviour) put 169.254 first.
    ranked = lan_pairing.rank_lan_addresses([
        ("192.168.56.1", "VirtualBox Host-Only Network", False),
        ("172.25.160.1", "vEthernet (WSL)", False),
        ("192.168.159.1", "VMware Network Adapter VMnet8", False),
        ("169.254.10.2", "Ethernet", False),
        ("127.0.0.1", "Loopback Pseudo-Interface 1", False),
        ("192.168.1.42", "Wi-Fi", True),
    ])
    assert ranked[0] == "192.168.1.42"
    assert "169.254.10.2" not in ranked  # link-local: phone cannot use it
    assert "127.0.0.1" not in ranked
    assert ranked[-1] in ("192.168.56.1", "172.25.160.1", "192.168.159.1")


def test_rank_default_route_and_real_adapter_beat_unknown():
    ranked = lan_pairing.rank_lan_addresses([
        ("10.0.0.9", None, False),
        ("192.168.0.20", "Ethernet", True),
        ("100.101.0.1", "Tailscale", False),  # CGNAT VPN, not Wi-Fi
    ])
    assert ranked == ["192.168.0.20", "10.0.0.9", "100.101.0.1"]


def test_rank_vpn_default_route_does_not_win():
    ranked = lan_pairing.rank_lan_addresses([
        ("10.8.0.2", "OpenVPN TAP-Windows6", True),
        ("192.168.1.42", "Wi-Fi", False),
    ])
    assert ranked[0] == "192.168.1.42"


def test_rank_no_usable_address_is_empty_not_loopback():
    assert lan_pairing.rank_lan_addresses([
        ("127.0.0.1", "Loopback", False),
        ("169.254.1.1", "Wi-Fi", False),
        ("0.0.0.0", None, False),
        ("not-an-ip", "Wi-Fi", False),
    ]) == []
    assert lan_pairing.rank_lan_addresses([]) == []


def test_rank_dedupes_and_merges_default_flag():
    ranked = lan_pairing.rank_lan_addresses([
        ("192.168.1.42", None, False),
        ("192.168.1.42", "Wi-Fi", True),
        ("192.168.1.50", "Ethernet", False),
    ])
    assert ranked == ["192.168.1.42", "192.168.1.50"]


# ---------------------------------------------------------------------------
# Pairing start honesty (route level)
# ---------------------------------------------------------------------------

@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/p23link.db")
    monkeypatch.delenv("SANGAM_BOUND_HOST", raising=False)
    monkeypatch.delenv("SANGAM_TLS", raising=False)
    monkeypatch.setattr(lan_pairing, "LAN_MARKER_FILE", tmp_path / "lan-enabled")
    # Hermetic: real host may be virtual-only (VM); the virtual-only
    # refusal has its own explicit-mock test below.
    monkeypatch.setattr(devices_routes, "lan_only_virtual", lambda: False)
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
    creds = {"username": "p23link_user", "password": "StrongPass123!"}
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


def test_qr_url_uses_best_lan_ip_never_loopback(client, monkeypatch):
    monkeypatch.setattr(devices_routes, "lan_ipv4_addresses",
                        lambda: ["192.168.1.42", "172.25.160.1"])
    h = headers(client)
    set_settings(client, h, LAN_ENABLED=True)
    r = client.post("/api/devices/pairing/start",
                    json={"device_name": "Phone"}, headers=h)
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["pair_url"].startswith("http://192.168.1.42:8001/pair#s=")
    assert "127.0.0.1" not in data["pair_url"]
    assert "localhost" not in data["pair_url"]
    assert data["lan_ips"] == ["192.168.1.42", "172.25.160.1"]


def test_pairing_blocked_when_bound_loopback_only(client, monkeypatch):
    # The default start.bat path: python start.py (no --lan) binds
    # 127.0.0.1 — a QR issued then can never open on a phone.
    monkeypatch.setenv("SANGAM_BOUND_HOST", "127.0.0.1")
    monkeypatch.setattr(devices_routes, "lan_ipv4_addresses",
                        lambda: ["192.168.1.42"])
    h = headers(client)
    set_settings(client, h, LAN_ENABLED=True)
    r = client.post("/api/devices/pairing/start",
                    json={"device_name": "Phone"}, headers=h)
    assert r.status_code == 409, r.text
    detail = r.json()["detail"]
    assert "only listening on this laptop" in detail
    assert "firewall" in detail.lower()
    lan = client.get("/api/devices/lan", headers=h).json()
    assert lan["state"] == "loopback_only" and lan["reachable"] is False


def test_pairing_blocked_when_no_lan_address(client, monkeypatch):
    monkeypatch.setattr(devices_routes, "lan_ipv4_addresses", lambda: [])
    h = headers(client)
    set_settings(client, h, LAN_ENABLED=True)
    r = client.post("/api/devices/pairing/start",
                    json={"device_name": "Phone"}, headers=h)
    assert r.status_code == 409, r.text
    assert "No Wi-Fi address" in r.json()["detail"]
    lan = client.get("/api/devices/lan", headers=h).json()
    assert lan["pair_url_base"] is None  # never a loopback QR base
    assert lan["state"] == "no_lan_address" and lan["reachable"] is False


def test_pairing_blocked_when_tls_required_but_not_serving(client, monkeypatch):
    monkeypatch.setattr(devices_routes, "lan_ipv4_addresses",
                        lambda: ["192.168.1.42"])
    h = headers(client)
    set_settings(client, h, LAN_ENABLED=True, LAN_REQUIRE_TLS=True)
    r = client.post("/api/devices/pairing/start",
                    json={"device_name": "Phone"}, headers=h)
    assert r.status_code == 409, r.text
    assert "encrypted" in r.json()["detail"].lower()


def test_lan_toggle_syncs_restart_marker(client, tmp_path):
    h = headers(client)
    marker = tmp_path / "lan-enabled"
    set_settings(client, h, LAN_ENABLED=True)
    assert marker.exists()
    set_settings(client, h, LAN_ENABLED=False)
    assert not marker.exists()


# ---------------------------------------------------------------------------
# Launcher: LAN-on in Settings => next normal start binds Wi-Fi
# ---------------------------------------------------------------------------

def _start_module():
    spec = importlib.util.spec_from_file_location(
        "start_launcher_p23link", _ROOT / "start.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_launcher_binds_lan_when_marker_present(tmp_path, monkeypatch):
    mod = _start_module()
    marker = tmp_path / "lan-enabled"
    monkeypatch.setattr(mod, "LAN_MARKER_FILE", marker)
    monkeypatch.delenv("SANGAM_LAN", raising=False)
    assert mod.lan_requested([]) is False
    marker.write_text("1\n", encoding="utf-8")
    assert mod.lan_requested([]) is True       # normal start.bat restart
    assert mod.lan_requested(["--no-lan"]) is False  # explicit escape
    backend, _ = mod.build_commands("python", lan=mod.lan_requested([]))
    assert "0.0.0.0" in backend


# ---------------------------------------------------------------------------
# Frontend guidance pins (plain language, exact URL, checklist)
# ---------------------------------------------------------------------------

def test_devices_panel_guidance_and_gating():
    js = (_ROOT / "mainfiles/frontend/js/features/settings/devices.js").read_text(encoding="utf-8")
    assert "Phone page not opening?" in js
    assert "same Wi-Fi" in js
    assert "firewall" in js.lower()
    assert "Private networks" in js
    assert "data.pair_url" in js  # exact URL shown for manual typing
    # Pair form must respect reachability, not only the LAN toggle.
    assert "lanReachable" in js


def test_pair_page_unreachable_ladder_mentions_firewall():
    js = (_ROOT / "mainfiles/frontend/js/features/auth/pair.js").read_text(encoding="utf-8")
    assert "firewall" in js.lower()
    assert "guest" in js.lower()


def test_pairing_blocked_when_only_virtual_adapters(client, monkeypatch):
    monkeypatch.setattr(devices_routes, "lan_ipv4_addresses",
                        lambda: ["192.168.56.1"])
    monkeypatch.setattr(devices_routes, "lan_only_virtual", lambda: True)
    h = headers(client)
    set_settings(client, h, LAN_ENABLED=True)
    r = client.post("/api/devices/pairing/start",
                    json={"device_name": "Phone"}, headers=h)
    assert r.status_code == 409, r.text
    assert "virtual network adapters" in r.json()["detail"]
    lan = client.get("/api/devices/lan", headers=h).json()
    assert lan["state"] == "virtual_only" and lan["reachable"] is False
