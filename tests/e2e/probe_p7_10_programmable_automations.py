"""Standalone browser probe for P7-10 programmable automations.

Real Chromium against a fresh scratch DB: create a weekdays@09:00
file-check automation with an expiry in the UI, run baseline ->
unchanged -> changed (file edited between runs), verify toasts,
card badges, history with diff, and edit-form round-trip.
Screenshots in test-results/p7-10-probe/ (internal only).
"""
from __future__ import annotations

import functools
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from cryptography.fernet import Fernet
from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
ARTIFACTS = ROOT / "test-results" / "p7-10-probe"

BOOT = """
import faulthandler; faulthandler.enable()
from unittest.mock import AsyncMock
import backend.providers.ollama as local_provider
local_provider.OllamaProvider.list_models = AsyncMock(return_value=[])
from backend import providers
providers.fetch_ollama_models = AsyncMock(return_value=[])
from backend.providers import model_discovery
model_discovery._ollama_reachable = AsyncMock(return_value=False)
import uvicorn; uvicorn.run('backend.main:app', host='127.0.0.1', port={port})
"""


class QuietHandler:
    def log_message(self, *_args):
        pass


class StubHandler(BaseHTTPRequestHandler, QuietHandler):
    """Captures POSTs from the backend's result-posting step."""

    received: list[dict] = []
    lock = threading.Lock()

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b""
        try:
            body = json.loads(raw or b"{}")
        except ValueError:
            body = {"_unparsable": raw.decode("utf-8", "replace")[:500]}
        with self.lock:
            self.received.append({
                "path": self.path,
                "headers": dict(self.headers),
                "json": body,
            })
        payload = json.dumps({"ok": True}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)


def _api(backend_url, path, data=None, token=None):
    req = urllib.request.Request(
        backend_url + path,
        data=json.dumps(data).encode() if data is not None else None,
        headers={"Content-Type": "application/json",
                 **({"Authorization": f"Bearer {token}"} if token else {})},
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(req, timeout=30) as resp:
        return resp.status, json.loads(resp.read() or b"{}")


class Backend:
    """The probe backend: start, graceful stop."""

    def __init__(self, snapshot, port, env, backend_cwd):
        self.snapshot = snapshot
        self.port = port
        self.env = env
        self.cwd = backend_cwd
        self.proc = None
        self.log_handle = None

    def start(self, log_name):
        self.log_handle = (ARTIFACTS / log_name).open("w", encoding="utf-8")
        self.proc = subprocess.Popen(
            [sys.executable, "-u", "-c", BOOT.format(port=self.port)],
            cwd=self.cwd, env=self.env,
            stdout=self.log_handle, stderr=subprocess.STDOUT)
        self.wait_ready()

    def wait_ready(self, timeout=120):
        backend_url = f"http://127.0.0.1:{self.port}"
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self.proc.poll() is not None:
                raise RuntimeError(
                    f"backend exited {self.proc.returncode} during start")
            try:
                with opener.open(backend_url + "/api/health", timeout=1) as resp:
                    if resp.status == 200:
                        return
            except (OSError, urllib.error.URLError):
                time.sleep(0.5)
        raise RuntimeError("backend startup timed out")

    def stop(self):
        if self.proc is not None and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait(timeout=10)
        self.proc = None
        if self.log_handle is not None:
            self.log_handle.close()
            self.log_handle = None


def api_get(page, path):
    return page.evaluate(
        "async (p) => { const {apiGet} = await import('/js/shared/http.js');"
        " return await (await apiGet(p)).json(); }", path)


def wait_until(desc, fn, timeout=60, interval=0.5):
    deadline = time.monotonic() + timeout
    last = None
    while time.monotonic() < deadline:
        try:
            value = fn()
        except Exception as exc:  # noqa: BLE001 — poll until timeout
            last = exc
            value = None
        if value:
            return value
        time.sleep(interval)
    raise AssertionError(f"timed out waiting for: {desc}"
                         + (f" (last error: {last})" if last else ""))


def main() -> int:
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="sangam-p710-") as temporary:
        snapshot = Path(temporary)
        paths = subprocess.check_output(
            ["git", "ls-files", "-z", "mainfiles"], cwd=ROOT).decode().split("\0")
        new_paths = subprocess.check_output(
            ["git", "ls-files", "--others", "--exclude-standard", "-z",
             "mainfiles/frontend/js", "mainfiles/backend"],
            cwd=ROOT).decode().split("\0")
        paths.extend(p for p in new_paths if p.endswith((".py", ".js")))
        for relative in filter(None, dict.fromkeys(paths)):
            source = ROOT / relative
            if source.is_file():
                dest = snapshot / relative
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, dest)
        # Local stub endpoint: the backend posts results here (no
        # real Slack/GitHub traffic). A second, closed port is the
        # failing endpoint for check 3.
        stub = ThreadingHTTPServer(("127.0.0.1", 0), StubHandler)
        threading.Thread(target=stub.serve_forever, daemon=True).start()
        stub_url = f"http://127.0.0.1:{stub.server_port}/hook"
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            dead_port = sock.getsockname()[1]
        dead_url = f"http://127.0.0.1:{dead_port}/hook"
        from http.server import SimpleHTTPRequestHandler

        class _Quiet(SimpleHTTPRequestHandler):
            def log_message(self, *_args):
                pass

        frontend = ThreadingHTTPServer(
            ("127.0.0.1", 0),
            functools.partial(_Quiet, directory=str(snapshot / "mainfiles/frontend")))
        threading.Thread(target=frontend.serve_forever, daemon=True).start()
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        frontend_url = f"http://127.0.0.1:{frontend.server_port}"
        frontend_alias = f"http://localhost:{frontend.server_port}"
        backend_url = f"http://127.0.0.1:{port}"
        code_workspace = snapshot / "code-workspace"
        code_workspace.mkdir()
        backend_cwd = snapshot / "backend-cwd"
        backend_cwd.mkdir()
        env = {k: v for k, v in os.environ.items() if k.upper() in {
            "PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "USERPROFILE",
            "APPDATA", "LOCALAPPDATA", "HOME"}}
        env.update(
            TEST_MODE="1", SANGAM_MOCK_PROVIDER="1", PYTHONUNBUFFERED="1",
            PYTHONPATH=str(snapshot / "mainfiles"),
            MASTER_KEY=Fernet.generate_key().decode(),
            DATABASE_URL="sqlite+aiosqlite:///" + str(backend_cwd / "probe.db"),
            ALLOWED_ORIGINS=json.dumps([frontend_url, frontend_alias]),
            FEATURE_MCP="false", FEATURE_LEARNING="true",
            OLLAMA_AUTO_START="false",
            VOICE_TTS_ENGINE="none", VOICE_STT_ENGINE="none",
            IMAGE_GEN_ENGINE="none",
            WORKSPACE_ROOT=str(code_workspace))
        backend = Backend(snapshot, port, env, backend_cwd)
        try:
            backend.start("backend.log")
            return _probe(frontend_url, backend_url, backend, code_workspace)
        finally:
            backend.stop()
            frontend.shutdown()
            frontend.server_close()
            stub.shutdown()
            stub.server_close()


def _ensure_logged_in(page, frontend_url):
    try:
        page.locator("#authUsername").wait_for(state="visible", timeout=3000)
    except Exception:  # noqa: BLE001 — no login form; session restoring
        page.wait_for_selector("#authOverlay.hidden", state="attached", timeout=30000)
        expect(page.locator("#messageInput")).to_be_visible(timeout=30000)
        return
    page.locator("#authUsername").fill("p710probe")
    page.locator("#authPassword").fill("Probe-Test-Password-123")
    page.locator("#authSubmit").click()
    expect(page.locator("#authOverlay")).to_have_class(
        re.compile("hidden"), timeout=30000)
    expect(page.locator("#messageInput")).to_be_visible(timeout=30000)


def _open_tab(page, tab_id, visible_selector):
    page.evaluate(
        "async (t) => { const {openToolTab} = await import('/js/features/tabs/tabs.js');"
        " openToolTab(t); }", tab_id)
    expect(page.locator(visible_selector)).to_be_visible(timeout=15000)


def _open_automations(page):
    _open_tab(page, "work.agents", "[data-agentsub='automations']")
    page.locator("[data-agentsub='automations']").click()
    expect(page.locator("#intgList")).to_be_visible(timeout=15000)


def _probe(frontend_url, backend_url, backend, code_workspace) -> int:
    (code_workspace / "watch.txt").write_text("price 10\n")
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            context = browser.new_context(
                viewport={"width": 1280, "height": 900}, service_workers="block")
            page = context.new_page()
            page_errors: list[str] = []
            page.on("pageerror", lambda err: page_errors.append(str(err)))
            page.route("**/*", lambda route: route.continue_()
                       if route.request.url.startswith((frontend_url + "/", backend_url + "/"))
                       else route.abort())
            context.add_init_script(
                "if (window === window.top) localStorage.setItem('sangam-api-base', "
                f"{json.dumps(backend_url + '/api')});")
            status, _ = _api(backend_url, "/api/auth/register", {
                "username": "p710probe", "password": "Probe-Test-Password-123"})
            assert status in (200, 201), f"register failed: {status}"
            page.goto(frontend_url, wait_until="domcontentloaded", timeout=60000)
            _ensure_logged_in(page, frontend_url)
            _open_automations(page)

            print("CHECK 1: create check automation in the UI")
            page.locator("#autoNew").click()
            expect(page.locator("#autoForm")).to_be_visible(timeout=15000)
            page.locator("#autoForm [name='name']").fill("Price watch")
            page.locator("#autoTrigger").select_option("weekdays")
            page.locator("#autoForm [name='schedule_time']").fill("09:00")
            page.locator("#autoAction").select_option("chat")
            page.locator("#autoForm [name='message']").fill("Price moved")
            page.locator("#autoCheckKind").select_option("file")
            page.locator("#autoForm [name='check_path']").fill("watch.txt")
            page.locator("#autoForm [name='expires_at']").fill("2027-12-31")
            page.locator("#autoForm button[type='submit']").click()
            auto = wait_until(
                "automation to appear",
                lambda: [a for a in api_get(page, "/automations").get("automations", [])
                         if a.get("name") == "Price watch"], timeout=30)[0]
            assert auto["trigger"] == "weekdays@09:00", auto
            assert auto["config"]["check"]["kind"] == "file", auto
            assert auto["expires_at"].startswith("2027-12-31"), auto
            card = page.locator(f"#autoList .hub-card[data-id='{auto['id']}']")
            expect(card).to_be_visible(timeout=30000)
            expect(card).to_contain_text("Weekdays at 09:00 UTC")
            expect(card).to_contain_text("check: file")
            expect(card).to_contain_text("ends 2027-12-31")
            print("PASS check 1: weekdays@09:00 + file check + expiry on card")

            print("CHECK 2: baseline then unchanged, no delivery")
            card.locator("[data-act='run']").click()
            expect(page.locator("body")).to_contain_text(
                "Check baseline recorded", timeout=30000)
            card = page.locator(f"#autoList .hub-card[data-id='{auto['id']}']")
            card.locator("[data-act='run']").click()
            expect(page.locator("body")).to_contain_text(
                "nothing changed", timeout=30000)
            card.locator("[data-act='history']").click()
            expect(page.locator("#autoDeliveries")).to_contain_text(
                "unchanged", timeout=30000)
            expect(page.locator("#autoDeliveries")).to_contain_text("no model call")
            print("PASS check 2: baseline + unchanged in history, no model call")

            print("CHECK 3: change fires with diff")
            (code_workspace / "watch.txt").write_text("price 12\n")
            card = page.locator(f"#autoList .hub-card[data-id='{auto['id']}']")
            card.locator("[data-act='run']").click()
            expect(page.locator("body")).to_contain_text(
                "Change detected", timeout=30000)
            card = page.locator(f"#autoList .hub-card[data-id='{auto['id']}']")
            expect(card).to_contain_text("Last check: price 12")
            card.locator("[data-act='history']").click()
            expect(page.locator("#autoDeliveries")).to_contain_text(
                "changed", timeout=30000)
            expect(page.locator("#autoDeliveries")).to_contain_text("+price 12")
            page.screenshot(path=str(ARTIFACTS / "check-changed-history.png"))
            print("PASS check 3: changed run + diff in history")

            print("CHECK 4: edit form round-trips check + expiry")
            card.locator("[data-act='edit']").click()
            expect(page.locator("#autoForm")).to_be_visible(timeout=15000)
            assert page.locator("#autoTrigger").input_value() == "weekdays"
            assert page.locator("#autoForm [name='schedule_time']").input_value() == "09:00"
            assert page.locator("#autoCheckKind").input_value() == "file"
            assert page.locator("#autoForm [name='check_path']").input_value() == "watch.txt"
            assert page.locator("#autoForm [name='expires_at']").input_value() == "2027-12-31"
            page.locator("#autoFormCancel").click()
            print("PASS check 4: edit form shows saved schedule/check/expiry")

            assert not page_errors, f"page errors: {page_errors}"
            print("PASS: all P7-10 probe checks passed (0 page errors)")
            return 0
        finally:
            browser.close()


if __name__ == "__main__":
    raise SystemExit(main())
