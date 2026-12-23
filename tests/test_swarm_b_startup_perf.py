"""SWARM-B backend startup/perf: lazy notifications, deferred
extension registration, warm stagger, startup timings in /health."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

os.environ.setdefault("TEST_MODE", "1")
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(ROOT / "mainfiles"))


def test_notifications_lazy_prefixes_and_order(monkeypatch):
    from backend import lazy_routes

    monkeypatch.setattr(lazy_routes, "_loaded", set())
    assert lazy_routes.modules_for_path("/api/notifications") == [
        "notifications_routes"]
    assert lazy_routes.modules_for_path("/api/v1/telling") == [
        "notifications_routes"]
    assert lazy_routes.modules_for_path("/api/undo/last") == [
        "notifications_routes"]
    assert lazy_routes.modules_for_path("/api/night/report") == [
        "notifications_routes"]
    # Shared segment: exact/literal prefixes mean channels/gotify
    # traffic never co-loads the inbox module.
    assert lazy_routes.modules_for_path(
        "/api/notifications/channels") == ["ops_routes"]
    assert lazy_routes.modules_for_path(
        "/api/notifications/gotify") == ["gotify_routes"]
    assert lazy_routes.modules_for_path(
        "/api/notifications/abc123/read") == ["notifications_routes"]
    assert lazy_routes.modules_for_path(
        "/api/notifications/reconcile") == ["notifications_routes"]
    # Core traffic loads nothing new.
    for core in ("/api/chats", "/api/user/settings", "/api/features",
                 "/api/chat/stream", "/health"):
        assert "notifications_routes" not in \
            lazy_routes.modules_for_path(core), core


def test_warm_delay_stagger(monkeypatch):
    from backend.main import _warm_delay

    monkeypatch.delenv("SANGAM_DESKTOP", raising=False)
    monkeypatch.delenv("SANGAM_WARM_DELAY", raising=False)
    # P51B76-D: this module sets TEST_MODE=1 at import, and
    # _desktop_warm_delay is 0 under TEST_MODE by design — the
    # desktop-total assert below could never pass as written.
    monkeypatch.delenv("TEST_MODE", raising=False)
    assert _warm_delay(10.0, 20.0) == 10.0  # web stagger
    monkeypatch.setenv("SANGAM_DESKTOP", "1")
    assert _warm_delay(10.0, 20.0) == 30.0  # desktop hang-fix total
    monkeypatch.setenv("SANGAM_WARM_DELAY", "0")
    assert _warm_delay(10.0, 20.0) == 10.0  # override kills extra


def test_fresh_import_defers_notifications_keeps_tables():
    script = """
import os, sys
os.environ.setdefault("TEST_MODE", "1")
sys.path.insert(0, "mainfiles")
from backend.api import router
from backend.database import Base
from backend.main import app
assert len(router.routes) == 34, len(router.routes)
assert len(Base.metadata.tables) == 188, len(Base.metadata.tables)
for table in ("telling_events", "undo_journal", "night_items"):
    assert table in Base.metadata.tables, table
assert "backend.api_routes.notifications_routes" not in sys.modules
assert "backend.document_capability" not in sys.modules
from fastapi.testclient import TestClient
with TestClient(app, raise_server_exceptions=False) as client:
    health = client.get("/health")
    assert health.status_code == 200, health.text
    startup = health.json()["startup"]
    assert startup["extensions_ready"] is True, startup  # TEST_MODE inline
    assert startup["ready_ms"] >= startup["db_ready_ms"] >= 0, startup
    # First hit reaches the real handler (401 unauthenticated),
    # on both mounts, and loads exactly the owner.
    assert client.get("/api/notifications").status_code == 401
    assert "backend.api_routes.notifications_routes" in sys.modules
    assert client.get("/api/v1/telling").status_code == 401
    assert client.get("/api/undo").status_code == 401
    assert client.get("/api/night/report").status_code == 401
    assert client.get("/api/notifications/channels").status_code == 401
    assert client.get("/api/notifications/gotify").status_code == 401
print("swarm-b-ok")
"""
    result = subprocess.run(
        [sys.executable, "-c", script], check=False, cwd=ROOT,
        capture_output=True, text=True, timeout=300)
    assert result.returncode == 0, result.stderr[-3000:]
    assert "swarm-b-ok" in result.stdout


def test_kill_switch_registers_notifications_eagerly():
    script = """
import os, sys
os.environ.setdefault("TEST_MODE", "1")
os.environ["SANGAM_LAZY_ROUTES"] = "0"
sys.path.insert(0, "mainfiles")
from backend.api import router
assert "backend.api_routes.notifications_routes" in sys.modules
assert len(router.routes) == 1287, len(router.routes)  # Y2 re-pin: +3 routes since 1284
print("kill-switch-ok")
"""
    result = subprocess.run(
        [sys.executable, "-c", script], check=False, cwd=ROOT,
        capture_output=True, text=True, timeout=300)
    assert result.returncode == 0, result.stderr[-3000:]
    assert "kill-switch-ok" in result.stdout
