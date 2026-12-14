"""Standalone browser probe for batch P3-25 (multimodal RAG: belongs_to
hierarchy + per-modality analysers + modality-aware ranking).

Drives the P3-25 Knowledge surfaces end to end in the REAL browser
against a fresh scratch DB with the mock provider (no live keys, no
user data, no live network):

1. isolated source snapshot + fresh sqlite DB + mock provider;
2. upload a real document (markdown with headings, a table, two
   equations and an image ref) through the API;
3. in Knowledge > Files, run a table query: the results show the
   "table" modality chip, the structured interpretation (headers +
   the "Revenue rises from 120 to 210" trend) and the section chain
   ("Revenue");
4. run a "show me the chart" query: the visual element ranks first
   with the "visual" chip and the honest "caption pending a vision
   model" line (no fabricated caption);
5. 0 page errors.

Run:
    .venv-linux/bin/python -u tests/e2e/probe_p3_25_multimodal_rag.py
Screenshots + backend logs land in test-results/p3-25-probe/ (internal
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
ARTIFACTS = ROOT / "test-results" / "p3-25-probe"

DOC = """# Quarterly Report

Intro paragraph about sales performance this year.

## Revenue

Table 1: Quarterly revenue by region.

| Quarter | Revenue | Units |
|---------|---------|-------|
| Q1 | 120 | 40 |
| Q2 | 150 | 55 |
| Q3 | 210 | 70 |

The revenue trend is strong across all regions.

## Method

The model is $$E = mc^2$$ and also $\\frac{a}{b} = c$.

![Quarterly sales chart](sales.png)
"""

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


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *_args):
        pass

    def copyfile(self, source, outputfile):
        with suppress(BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
            super().copyfile(source, outputfile)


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
    with tempfile.TemporaryDirectory(prefix="sangam-p325-") as temporary:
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
            DATABASE_URL=f"sqlite+aiosqlite:///{snapshot / 'test.db'}",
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


def _ensure_logged_in(page, frontend_url):
    try:
        page.locator("#authUsername").wait_for(state="visible", timeout=3000)
    except Exception:  # noqa: BLE001 — no login form; session restoring
        page.wait_for_selector("#authOverlay.hidden", state="attached", timeout=30000)
        expect(page.locator("#messageInput")).to_be_visible(timeout=30000)
        return
    page.locator("#authUsername").fill("p325probe")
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
            status, creds = _api(backend_url, "/api/auth/register", {
                "username": "p325probe", "password": "Probe-Test-Password-123"})
            assert status in (200, 201), f"register failed: {status}"
            token = creds["access_token"]
            csrf = creds.get("csrf_token", "")

            # ---- Check 1: upload a real multimodal document via the API ----
            print("CHECK 1: upload document with table + equations + image ref")
            resp = page.request.post(
                backend_url + "/api/files",
                multipart={"file": {"name": "report.md",
                                    "mimeType": "text/markdown",
                                    "buffer": DOC.encode()}},
                headers={"Authorization": f"Bearer {token}",
                         "X-CSRF-Token": csrf})
            assert resp.status in (200, 201), f"upload failed: {resp.status} {resp.text()}"
            file_id = resp.json()["file_id"]
            print(f"  uploaded as {file_id}")

            page.goto(frontend_url, wait_until="domcontentloaded", timeout=60000)
            _ensure_logged_in(page, frontend_url)

            # ---- Check 2: table query shows the structured interpretation ----
            print("CHECK 2: table query returns interpretation + section chain")
            _open_tab(page, "knowledge", "button[data-knsection='files']")
            page.locator("button[data-knsection='files']").click()
            expect(page.locator("#knRetrieveQ")).to_be_visible(timeout=15000)
            page.locator("#knRetrieveQ").fill("quarterly revenue table")
            page.locator("#knRetrieveBtn").click()
            results = page.locator("#knRetrieveResults")
            expect(results).to_contain_text("table", timeout=30000)
            expect(results).to_contain_text("Revenue rises from 120 to 210")
            expect(results).to_contain_text("Quarter, Revenue, Units")
            expect(results).to_contain_text("Revenue")
            print("  table chip + trend + headers + section chain shown")
            page.screenshot(path=str(ARTIFACTS / "table-retrieval.png"))

            # ---- Check 3: chart query ranks the visual element first ----
            print("CHECK 3: 'show me the chart' ranks the visual element first")
            page.locator("#knRetrieveQ").fill("show me the chart")
            page.locator("#knRetrieveBtn").click()
            expect(results).to_contain_text("visual", timeout=30000)
            first = results.locator(".kn-mem").first
            expect(first).to_contain_text("visual")
            expect(first).to_contain_text("caption pending a vision model")
            assert "Quarterly sales chart" in first.inner_text()
            print("  visual chip first, honest no-caption line shown")
            page.screenshot(path=str(ARTIFACTS / "chart-retrieval.png"))

            assert not page_errors, f"page errors: {page_errors}"
            print("PASS: all P3-25 probe checks passed")
            return 0
        finally:
            browser.close()


if __name__ == "__main__":
    raise SystemExit(main())
