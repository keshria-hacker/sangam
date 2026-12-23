"""P7-2b mobile QR pairing: URL+fragment secret, request-bound approval,
failure-only rate limits, LanGate, same-origin frontend, cookie token."""
from __future__ import annotations

import asyncio
import hashlib
import os
import re
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlparse

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

import backend.api_routes.devices_routes  # noqa: E402,F401
import pytest  # noqa: E402
from backend import lan_pairing  # noqa: E402
from backend.config import settings  # noqa: E402
from backend.database import AsyncSessionLocal, Base, get_engine, reset_engine_for_testing  # noqa: E402
from backend.main import create_app  # noqa: E402
from backend.ratelimit_redis import reset_rate_limit_store_for_testing  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path}/p72b.db")
    monkeypatch.delenv("SANGAM_BOUND_HOST", raising=False)
    monkeypatch.delenv("SANGAM_TLS", raising=False)
    # FIX21-E2E: stub adapter detection so the lifecycle tests run
    # on virtual-only machines (CI/VM) too. Product behaviour is
    # unchanged: pairing start still refuses 409 when only virtual
    # adapters exist (probe_fix21_e2e J11); these tests exercise
    # the request/approve/claim lifecycle behind a real Wi-Fi IP.
    from backend.api_routes import devices_routes
    monkeypatch.setattr(devices_routes, "lan_ipv4_addresses",
                        lambda: ["192.168.1.10"])
    monkeypatch.setattr(devices_routes, "lan_only_virtual",
                        lambda: False)
    reset_engine_for_testing()
    reset_rate_limit_store_for_testing()
    lan_pairing.PAIRINGS.clear()
    if hasattr(lan_pairing, "reset_lan_gate_cache"):
        lan_pairing.reset_lan_gate_cache()

    async def _create_all():
        async with get_engine().begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def phone(ip="192.168.1.50"):
    return TestClient(create_app(), client=(ip, 40000))


def headers(client):
    creds = {"username": "p72b_user", "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}", "X-CSRF-Token": data["csrf_token"]}


def set_settings(client, h, **kw):
    cur = client.get("/api/user/settings", headers=h).json().get("settings", {})
    r = client.put("/api/user/settings", json={"settings": {**cur, **kw}}, headers=h)
    assert r.status_code == 200, r.text
    if hasattr(lan_pairing, "reset_lan_gate_cache"):
        lan_pairing.reset_lan_gate_cache()


def start(client, h, name="Phone"):
    r = client.post("/api/devices/pairing/start", json={"device_name": name}, headers=h)
    assert r.status_code == 200, r.text
    return r.json()


def secret_of(pairing):
    frag = urlparse(pairing["pair_url"]).fragment
    return parse_qs(frag)["s"][0]


def test_pair_url_fragment_secret_and_approve_requires_request(client):
    h = headers(client)
    set_settings(client, h, LAN_ENABLED=True)
    p = start(client, h)
    assert re.fullmatch(r"\d{6}", p["code"])
    url = urlparse(p["pair_url"])
    assert url.path == "/pair" and url.port == 8001
    secret = secret_of(p)
    assert len(secret) >= 22  # token_urlsafe(16) = 128-bit
    assert p["payload"] == p["pair_url"]  # QR encodes the URL, not JSON
    assert secret not in p["pair_url"].split("#")[0]

    async def row():
        from backend.lan_pairing import PendingPairing
        async with AsyncSessionLocal() as s:
            return await s.get(PendingPairing, p["pairing_id"])
    r = asyncio.run(row())
    assert r.secret_hash == hashlib.sha256(secret.encode()).hexdigest()
    assert secret not in (r.secret_hash or "")

    # Approval binds to a requesting device: nothing to approve yet.
    r = client.post(f"/api/devices/pairing/{p['pairing_id']}/approve", json={}, headers=h)
    assert r.status_code == 409

    ph = phone()
    r = ph.post("/api/devices/pairing/request",
                json={"secret": secret, "device_name": "Abhishek phone"},
                headers={"User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0)"})
    assert r.status_code == 200, r.text
    # P51B117-D: expires_at rides along so the phone waiting
    # screen counts down to the real expiry.
    body = r.json()
    assert body["pairing_id"] == p["pairing_id"]
    assert body["status"] == "requested"
    assert body["expires_at"] == p["expires_at"]
    assert 0 < body["expires_in_seconds"] <= 300

    listed = client.get("/api/devices/pairing", headers=h).json()["pairings"]
    mine = [x for x in listed if x["pairing_id"] == p["pairing_id"]][0]
    assert mine["status"] == "requested"
    assert mine["requested_ip"] == "192.168.1.50"
    assert "iPhone" in mine["requested_ua"]
    assert mine["device_name"] == "Abhishek phone"

    # Polling while waiting: 202, never locks out (poll-lockout fix).
    for _ in range(20):
        r = ph.post("/api/devices/pairing/claim",
                    json={"pairing_id": p["pairing_id"], "secret": secret})
        assert r.status_code == 202 and r.json()["status"] == "waiting"

    r = client.post(f"/api/devices/pairing/{p['pairing_id']}/approve", json={}, headers=h)
    assert r.status_code == 200 and r.json()["status"] == "approved"

    r = ph.post("/api/devices/pairing/claim",
                json={"pairing_id": p["pairing_id"], "secret": secret})
    assert r.status_code == 200, r.text
    body = r.json()
    assert "token" not in body  # HttpOnly cookie, never JS-readable
    assert body["device_id"] and body["auth"] == "cookie"
    set_cookie = r.headers.get("set-cookie", "")
    assert "sangam_session=" in set_cookie and "HttpOnly" in set_cookie
    assert "sangam_csrf=" in set_cookie
    # Cookie alone authenticates (phone context), host session unaffected.
    assert ph.get("/api/devices").status_code == 200
    assert client.get("/api/devices", headers=h).status_code == 200
    # Single issue.
    r = ph.post("/api/devices/pairing/claim",
                json={"pairing_id": p["pairing_id"], "secret": secret})
    assert r.status_code == 404


def test_manual_code_request_and_denied(client):
    h = headers(client)
    set_settings(client, h, LAN_ENABLED=True)
    p = start(client, h)
    ph = phone()
    r = ph.post("/api/devices/pairing/request",
                json={"code": p["code"], "device_name": "Manual phone"})
    assert r.status_code == 200 and r.json()["pairing_id"] == p["pairing_id"]
    r = client.post(f"/api/devices/pairing/{p['pairing_id']}/deny", json={}, headers=h)
    assert r.status_code == 200
    r = ph.post("/api/devices/pairing/claim", json={"code": p["code"]})
    assert r.status_code == 403 and r.json()["detail"] == "pairing_denied"


def test_failure_only_limits_per_ip_and_global(client):
    h = headers(client)
    set_settings(client, h, LAN_ENABLED=True)
    p = start(client, h)
    ph = phone("192.168.1.60")
    for i in range(5):
        r = ph.post("/api/devices/pairing/request", json={"code": f"00000{i}"})
        assert r.status_code == 404
    r = ph.post("/api/devices/pairing/request", json={"code": p["code"]})
    assert r.status_code == 429
    # A different IP is not locked by the first IP's failures...
    assert phone("192.168.1.61").post(
        "/api/devices/pairing/request", json={"code": "000009"}).status_code == 404
    # ...but the global cap (20/15min) stops IP rotation.
    for i in range(14):
        phone(f"192.168.2.{i}").post("/api/devices/pairing/request", json={"code": "000008"})
    r = phone("192.168.3.9").post("/api/devices/pairing/request", json={"code": p["code"]})
    assert r.status_code == 429


def test_per_pairing_burn(client):
    h = headers(client)
    set_settings(client, h, LAN_ENABLED=True)
    p = start(client, h)
    secret = secret_of(p)
    for i in range(10):
        r = phone(f"192.168.4.{i}").post(
            "/api/devices/pairing/claim",
            json={"pairing_id": p["pairing_id"], "secret": "wrong-secret-value"})
        assert r.status_code == 404
    r = phone("192.168.4.99").post(
        "/api/devices/pairing/request", json={"secret": secret})
    assert r.status_code == 404  # burned


def test_lan_off_claim_generic_and_gate_dark(client):
    h = headers(client)
    set_settings(client, h, LAN_ENABLED=True)
    p = start(client, h)
    set_settings(client, h, LAN_ENABLED=False)
    ph = phone()
    r = ph.post("/api/devices/pairing/request", json={"secret": secret_of(p)})
    assert r.status_code in (403, 404)  # gate or generic claim failure
    r = ph.get("/pair")
    assert r.status_code == 403
    r = ph.get("/api/devices")
    assert r.status_code == 403
    # Loopback host unaffected.
    assert client.get("/pair").status_code == 200
    assert client.get("/api/devices", headers=h).status_code == 200
    # LAN on: phone can load pair page.
    set_settings(client, h, LAN_ENABLED=True)
    assert phone().get("/pair").status_code == 200


def test_tls_required_gate(client):
    h = headers(client)
    set_settings(client, h, LAN_ENABLED=True, LAN_REQUIRE_TLS=True)
    r = phone().get("/pair")
    assert r.status_code == 403 and "TLS" in r.text
    assert client.get("/pair").status_code == 200  # loopback exempt


def test_static_frontend_same_origin_no_shadow(client):
    r = client.get("/", headers={"Accept": "text/html"})
    assert r.status_code == 200 and "<html" in r.text.lower()
    assert "no-store" in r.headers.get("cache-control", "")
    r = client.get("/pair")
    assert r.status_code == 200 and "<html" in r.text.lower()
    assert client.get("/js/shared/http.js").status_code == 200
    assert client.get("/manifest.json").status_code == 200
    r = client.get("/api/definitely-not-a-route")
    assert r.status_code == 404 and "<html" not in r.text.lower()
    assert client.get("/health").status_code in (200, 503)
    r = client.get("/some/spa/path", headers={"Accept": "text/html"})
    assert r.status_code == 200 and "<html" in r.text.lower()


def test_lan_info_bound_and_tls(client, monkeypatch):
    h = headers(client)
    data = client.get("/api/devices/lan", headers=h).json()
    assert data["bound_host"] in (None, "127.0.0.1")
    assert data["tls"] is False
    assert data["pair_url_base"].endswith(":8001")
    assert data["mdns_hostname"] == "sangam.local"


def test_requested_survives_restart(client):
    h = headers(client)
    set_settings(client, h, LAN_ENABLED=True)
    p = start(client, h)
    secret = secret_of(p)
    assert phone().post("/api/devices/pairing/request",
                        json={"secret": secret, "device_name": "Restart phone"}).status_code == 200
    lan_pairing.PAIRINGS.clear()  # restart
    listed = client.get("/api/devices/pairing", headers=h).json()["pairings"]
    mine = [x for x in listed if x["pairing_id"] == p["pairing_id"]][0]
    assert mine["status"] == "requested" and mine["requested_ip"] == "192.168.1.50"
    assert client.post(f"/api/devices/pairing/{p['pairing_id']}/approve",
                       json={}, headers=h).status_code == 200
    lan_pairing.PAIRINGS.clear()
    r = phone().post("/api/devices/pairing/claim",
                     json={"pairing_id": p["pairing_id"], "secret": secret})
    assert r.status_code == 200, r.text


def test_mdns_sangam_local_and_txt():
    from backend import mdns
    adv = mdns.local_advertisement(8001, ["192.168.1.42"])
    assert adv["txt"]["path"] == "/pair"
    assert adv["hostname"] == "sangam.local"
    # Build an A query for sangam.local and check the responder answer.
    import struct
    qname = b"".join(bytes([len(x)]) + x.encode() for x in ("sangam", "local")) + b"\x00"
    query = struct.pack(">HHHHHH", 0x1234, 0, 1, 0, 0, 0) + qname + struct.pack(">HH", 1, 1)
    resp = mdns.build_sangam_local_response(query, ["192.168.1.42"])
    assert resp is not None and b"\xc0\xa8\x01\x2a" in resp
    other = struct.pack(">HHHHHH", 1, 0, 1, 0, 0, 0) + \
        b"\x05other\x05local\x00" + struct.pack(">HH", 1, 1)
    assert mdns.build_sangam_local_response(other, ["192.168.1.42"]) is None
    assert callable(mdns.stop_mdns)


def test_start_py_lan_tls_commands():
    import importlib.util
    spec = importlib.util.spec_from_file_location("start_launcher_p72b", _ROOT / "start.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    backend, _frontend = mod.build_commands("python")
    assert "127.0.0.1" in backend
    backend, _ = mod.build_commands("python", lan=True)
    assert "0.0.0.0" in backend
    env = mod.backend_env(lan=True, tls=True)
    assert env["SANGAM_BOUND_HOST"] == "0.0.0.0" and env["SANGAM_TLS"] == "1"
    backend, _ = mod.build_commands("python", lan=True, tls=True)
    assert any(a.startswith("--ssl-certfile") for a in backend)
