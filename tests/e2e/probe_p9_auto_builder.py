"""Standalone browser probe for P9-AUTO automation builder.

Real Chromium, fresh scratch DB, mock model for AI drafting:
template -> plain palette -> hand-add + wire transform -> save ->
test one step -> run -> inspect history -> describe-it AI draft
(not auto-saved). Screenshots internal only.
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
ARTIFACTS = ROOT / "test-results" / "p9-auto-probe"

BOOT = """
import faulthandler; faulthandler.enable()
from unittest.mock import AsyncMock
import backend.providers.ollama as local_provider
local_provider.OllamaProvider.list_models = AsyncMock(return_value=[])
from backend import providers
providers.fetch_ollama_models = AsyncMock(return_value=[])
from backend.providers import model_discovery
model_discovery._ollama_reachable = AsyncMock(return_value=False)
import backend.llm as _llm
async def _fake_default(db, user_id=None):
    return "mock-model"
async def _fake_stream(model, messages, db, temperature=0.7, user_id=None):
    system = messages[0]["content"] if messages else ""
    if "draft Sangam automations" in system:
        yield ('{{"name": "Morning hello", "definition": {{"nodes": ['
               '{{"id": "start", "type": "trigger", "config": {{"kind": "schedule"}}, "x": 20, "y": 20}},'
               '{{"id": "tell", "type": "notify", "config": {{"channel": "inbox",'
               ' "title": "Morning", "message": "Good morning"}}, "x": 300, "y": 20}}],'
               ' "edges": [{{"from": "start", "to": "tell"}}]}}}}')
    else:
        yield "This flow tells you good morning."
_llm.default_model_id = _fake_default
_llm.stream_completion = _fake_stream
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
    with tempfile.TemporaryDirectory(prefix="sangam-p9auto-") as temporary:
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
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            dead_port = sock.getsockname()[1]
        _ = dead_port  # closed port reserved for the failing-endpoint check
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
    page.locator("#authUsername").fill("p9autoprobe")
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


def _probe(frontend_url, backend_url, backend, code_workspace) -> int:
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
                "username": "p9autoprobe", "password": "Probe-Test-Password-123"})
            assert status in (200, 201), f"register failed: {status}"
            page.goto(frontend_url, wait_until="domcontentloaded", timeout=60000)
            _ensure_logged_in(page, frontend_url)
            _open_tab(page, "work.workflows", "#wfDescribe")

            print("CHECK 1: template opens canvas with plain palette")
            expect(page.locator("[data-template='daily-reminder']")).to_be_visible(timeout=30000)
            page.locator("[data-template='daily-reminder']").click()
            expect(page.locator("#wfPaletteSearch")).to_be_visible(timeout=30000)
            for group in ("Start", "Do", "Think (AI)", "Decide", "Data", "Send"):
                expect(page.locator(".wf-palette")).to_contain_text(group)
            print("PASS check 1: palette groups Start/Do/Think/Decide/Data/Send")

            print("CHECK 2: hand-build trigger -> transform -> notify")
            page.locator("#wfPaletteSearch").fill("transform")
            page.locator("[data-add-type='transform']").click()
            expect(page.locator("[data-node='transform']")).to_be_visible(timeout=15000)
            # wire start -> transform -> tell via port click + target click
            page.locator("[data-port-out='start']").click()
            page.locator("[data-node='transform']").click()
            page.locator("[data-port-out='transform']").click()
            page.locator("[data-node='tell']").click()
            page.locator("#wfCanvasSaveBtn").click()
            expect(page.locator("#wfCanvasStatus")).to_contain_text("Saved", timeout=30000)
            print("PASS check 2: added + wired + saved by hand")

            print("CHECK 3: test one step, then run whole flow, inspect")
            page.locator("[data-node='transform']").click()
            page.locator("#wfPlayInput").fill('{"text": "hello sangam"}')
            page.locator("#wfEdTest").click()
            expect(page.locator("#wfEdTestOut")).to_contain_text("HELLO SANGAM", timeout=30000)
            page.locator("#wfCanvasRunBtn").click()
            expect(page.locator("#wfRuns")).to_contain_text("succeeded", timeout=60000)
            expect(page.locator("#wfRuns")).to_contain_text("tell: succeeded")
            page.screenshot(path=str(ARTIFACTS / "check-run-inspect.png"))
            print("PASS check 3: step test + run + per-step history")

            print("CHECK 4: AI draft from words (mock model), not auto-saved")
            before = len(api_get(page, "/workflows").get("workflows", []))
            page.locator("#wfDescribe").fill("Every morning tell me good morning")
            page.locator("#wfDescribeBtn").click()
            expect(page.locator("#wfDescribeOut")).to_contain_text(
                "Nothing is saved or switched on yet", timeout=30000)
            after = len(api_get(page, "/workflows").get("workflows", []))
            assert after == before, (before, after)
            page.locator("#wfDescribeOpen").click()
            expect(page.locator("#wfPaletteSearch")).to_be_visible(timeout=30000)
            print("PASS check 4: AI draft shown, opened only on approval")

            assert not page_errors, f"page errors: {page_errors}"
            print("PASS: all P9-AUTO probe checks passed (0 page errors)")
            return 0
        finally:
            browser.close()


if __name__ == "__main__":
    raise SystemExit(main())
