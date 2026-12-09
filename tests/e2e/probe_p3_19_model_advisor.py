"""Standalone browser probe for batch P3-19 (model advisor).

Drives the P3-19 Model Fit advisor end to end in the REAL browser
against a fresh scratch DB with the mock provider (no live keys, no
user data, no live network):

1. isolated source snapshot + fresh sqlite DB + mock provider;
2. open Settings > Providers & routing (Models category): the Model
   Fit section shows the hardware line — on this machine (no GPU
   tool answers) VRAM renders as "unknown", the honest value;
3. "Recommend models" returns a ranked list with a model that fits
   ("fits on this machine") above one that does not;
4. "Score my providers' models" reports the providers' models (or
   honestly none) and says local Ollama is not reachable, so a
   benchmark is unavailable until it is running;
5. benchmark: either reports measured tokens/s for the mock default
   model, or an honest "Could not benchmark" message — never a fake
   number and never a crash;
6. 0 page errors.

Run:
    .venv-linux/bin/python -u tests/e2e/probe_p3_19_model_advisor.py
Screenshots + backend logs land in test-results/p3-19-probe/ (internal
verification only; nothing is sent anywhere).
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
import urllib.request
from contextlib import suppress
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from cryptography.fernet import Fernet
from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
ARTIFACTS = ROOT / "test-results" / "p3-19-probe"

BOOT = """
import faulthandler; faulthandler.enable()
from unittest.mock import AsyncMock
import backend.providers.ollama as local_provider
local_provider.OllamaProvider.list_models = AsyncMock(return_value=[])
from backend import providers
providers.fetch_ollama_models = AsyncMock(return_value=[])
from backend.providers import model_discovery
model_discovery._ollama_reachable = AsyncMock(return_value=False)
from backend.providers import mock_provider
orig = mock_provider.mock_model_info
def _mock_info():
    m = orig(); m.capabilities.tools = True; return m
mock_provider.mock_model_info = _mock_info
import uvicorn; uvicorn.run('backend.main:app', host='127.0.0.1', port={port})
"""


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
            [sys.executable, "-u", "-c", BOOT.replace("{port}", str(self.port))],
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


def main() -> int:
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="sangam-p319-") as temporary:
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
        frontend = ThreadingHTTPServer(
            ("127.0.0.1", 0),
            functools.partial(QuietHandler, directory=str(snapshot / "mainfiles/frontend")))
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
            DATABASE_URL=f"sqlite+aiosqlite:///{snapshot}/probe.db",
            ALLOWED_ORIGINS=json.dumps([frontend_url, frontend_alias]),
            FEATURE_MCP="false", FEATURE_LEARNING="true",
            OLLAMA_AUTO_START="false",
            VOICE_TTS_ENGINE="none", VOICE_STT_ENGINE="none",
            IMAGE_GEN_ENGINE="none",
            WORKSPACE_ROOT=str(code_workspace))
        backend = Backend(snapshot, port, env, backend_cwd)
        try:
            backend.start("backend.log")
            return _probe(frontend_url, backend_url)
        finally:
            backend.stop()
            frontend.shutdown()
            frontend.server_close()


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *_args):
        pass

    def copyfile(self, source, outputfile):
        with suppress(BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
            super().copyfile(source, outputfile)


def _ensure_logged_in(page, frontend_url):
    try:
        page.locator("#authUsername").wait_for(state="visible", timeout=3000)
    except Exception:  # noqa: BLE001 — no login form; session restoring
        page.wait_for_selector("#authOverlay.hidden", state="attached", timeout=30000)
        expect(page.locator("#messageInput")).to_be_visible(timeout=30000)
        return
    page.locator("#authUsername").fill("p319probe")
    page.locator("#authPassword").fill("Probe-Test-Password-123")
    page.locator("#authSubmit").click()
    expect(page.locator("#authOverlay")).to_have_class(
        re.compile("hidden"), timeout=30000)
    expect(page.locator("#messageInput")).to_be_visible(timeout=30000)


def _open_settings_models(page):
    page.locator("#tabAdd").click()
    page.locator('[data-tab-page="settings"]').click()
    page.wait_for_timeout(2000)
    page.locator('[data-cat="models"]').click()
    page.wait_for_timeout(2000)
    expect(page.locator(".fit-section")).to_be_visible(timeout=20000)


def _probe(frontend_url, backend_url) -> int:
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
                "username": "p319probe", "password": "Probe-Test-Password-123"})
            assert status in (200, 201), f"register failed: {status}"
            page.goto(frontend_url, wait_until="domcontentloaded", timeout=60000)
            _ensure_logged_in(page, frontend_url)

            # ---- Check 1: Model Fit section + honest hardware ----
            print("CHECK 1: Settings > Models shows the Model Fit section + hardware")
            _open_settings_models(page)
            hw = page.locator("[data-fit-hardware]")
            expect(hw).to_contain_text("Hardware:", timeout=20000)
            # This machine has no GPU tool answering: VRAM is honestly unknown.
            expect(hw).to_contain_text("VRAM unknown")
            print(f"  hardware line: {hw.inner_text()!r}")

            # ---- Check 2: ranked recommendations, fit above non-fit ----
            print("CHECK 2: Recommend models ranks a fitting model above a non-fitting one")
            page.get_by_role("button", name="Recommend models").click()
            rec_status = page.locator("[data-fit-recommend-status]")
            expect(rec_status).to_contain_text("Found", timeout=20000)
            recs = page.locator("[data-fit-recommend-out]")
            expect(recs).to_contain_text("fits on this machine")
            expect(recs).to_contain_text("does not fit on this machine")
            rows = recs.locator(".fit-row")
            first_fit = rows.first.inner_text()
            assert "fits on this machine" in first_fit, (
                f"first ranked row must fit, got: {first_fit!r}")
            print(f"  {rec_status.inner_text()!r}; first row fits")

            # ---- Check 3: providers' models scored, Ollama honestly unreachable ----
            print("CHECK 3: Score my providers' models + Ollama reachability")
            page.get_by_role("button", name="Score my providers' models").click()
            prov_status = page.locator("[data-fit-providers-status]")
            expect(prov_status).to_contain_text("Local Ollama is not reachable", timeout=20000)
            assert "benchmarks are unavailable" in prov_status.inner_text(), (
                f"status must say benchmarks are unavailable: {prov_status.inner_text()!r}")
            print(f"  {prov_status.inner_text()!r}")

            # ---- Check 4: benchmark — measured number or honest unavailable ----
            print("CHECK 4: benchmark reports measured tok/s or honest unavailability")
            page.get_by_role("button", name="Benchmark").click()
            bench_out = page.locator("[data-fit-bench-out]")
            # Wait for the interim "Benchmarking…" text to be replaced by
            # the measured result or the honest failure.
            expect(bench_out).to_have_text(
                re.compile(r"tokens/s|Could not benchmark"), timeout=30000)
            text = bench_out.inner_text()
            assert ("tokens/s" in text) or ("Could not benchmark" in text), (
                f"benchmark must report tok/s or honest failure, got: {text!r}")
            print(f"  benchmark: {text!r}")
            page.screenshot(path=str(ARTIFACTS / "model-advisor.png"))

            assert not page_errors, f"page errors: {page_errors}"
            print("PASS: all P3-19 probe checks passed")
            return 0
        finally:
            browser.close()


if __name__ == "__main__":
    raise SystemExit(main())
