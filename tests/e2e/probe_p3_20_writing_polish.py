"""Standalone browser probe for batch P3-20 (Writing polish).

Drives the P3-20 surface end to end in the REAL browser against a fresh
scratch DB with the mock provider (no live keys, no user data):

1. isolated source snapshot + fresh sqlite DB + mock provider;
2. open Create -> Writing Studio -> Writing polish panel;
3. paste a draft with planted errors, run the check, assert the
   underlines + suggestions render (5 fixes);
4. accept the repeated-word fix, assert the textarea reflects exactly
   that fix and nothing else;
5. reject the typo suggestion, assert the text is unchanged and the
   suggestion is gone while the other suggestions remain;
6. 0 page errors throughout.

Run:
    .venv-linux/bin/python -u tests/e2e/probe_p3_20_writing_polish.py
Screenshots + backend logs land in test-results/p3-20-probe/ (internal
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
ARTIFACTS = ROOT / "test-results" / "p3-20-probe"

# Planted errors: repeated word, typo, a/an, double comparative,
# space before punctuation. One of each mapped fix rule, no review noise.
PLANTED = (
    "The the quick brown fox is here. "
    "Teh dog was a apple and more better than the rest ."
)
ACCEPT_ONE = (
    "The quick brown fox is here. "
    "Teh dog was a apple and more better than the rest ."
)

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
        headers={
            "Content-Type": "application/json",
            **({"Authorization": f"Bearer {token}"} if token else {}),
        },
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(req, timeout=30) as resp:
        return resp.status, json.loads(resp.read() or b"{}")


class Backend:
    """The probe backend: start on a scratch DB, graceful stop."""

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
            cwd=self.cwd,
            env=self.env,
            stdout=self.log_handle,
            stderr=subprocess.STDOUT,
        )
        self.wait_ready()

    def wait_ready(self, timeout=120):
        backend_url = f"http://127.0.0.1:{self.port}"
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self.proc.poll() is not None:
                raise RuntimeError(f"backend exited {self.proc.returncode} during start")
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
    with tempfile.TemporaryDirectory(prefix="sangam-p320-") as temporary:
        snapshot = Path(temporary)
        paths = (
            subprocess.check_output(["git", "ls-files", "-z", "mainfiles"], cwd=ROOT)
            .decode()
            .split("\0")
        )
        new_paths = (
            subprocess.check_output(
                [
                    "git",
                    "ls-files",
                    "--others",
                    "--exclude-standard",
                    "-z",
                    "mainfiles/frontend/js",
                    "mainfiles/backend",
                ],
                cwd=ROOT,
            )
            .decode()
            .split("\0")
        )
        paths.extend(p for p in new_paths if p.endswith((".py", ".js")))
        for relative in filter(None, dict.fromkeys(paths)):
            source = ROOT / relative
            if source.is_file():
                dest = snapshot / relative
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, dest)
        frontend = ThreadingHTTPServer(
            ("127.0.0.1", 0),
            functools.partial(QuietHandler, directory=str(snapshot / "mainfiles/frontend")),
        )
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
        env = {
            k: v
            for k, v in os.environ.items()
            if k.upper()
            in {
                "PATH",
                "SYSTEMROOT",
                "WINDIR",
                "TEMP",
                "TMP",
                "USERPROFILE",
                "APPDATA",
                "LOCALAPPDATA",
                "HOME",
            }
        }
        env.update(
            TEST_MODE="1",
            SANGAM_MOCK_PROVIDER="1",
            PYTHONUNBUFFERED="1",
            PYTHONPATH=str(snapshot / "mainfiles"),
            MASTER_KEY=Fernet.generate_key().decode(),
            DATABASE_URL=f"sqlite+aiosqlite:///{snapshot}/probe.db",
            ALLOWED_ORIGINS=json.dumps([frontend_url, frontend_alias]),
            FEATURE_MCP="false",
            FEATURE_LEARNING="true",
            OLLAMA_AUTO_START="false",
            VOICE_TTS_ENGINE="none",
            VOICE_STT_ENGINE="none",
            IMAGE_GEN_ENGINE="none",
            WORKSPACE_ROOT=str(code_workspace),
        )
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
    page.locator("#authUsername").fill("p320probe")
    page.locator("#authPassword").fill("Probe-Test-Password-123")
    page.locator("#authSubmit").click()
    expect(page.locator("#authOverlay")).to_have_class(re.compile("hidden"), timeout=30000)
    expect(page.locator("#messageInput")).to_be_visible(timeout=30000)


def _probe(frontend_url, backend_url) -> int:
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            context = browser.new_context(
                viewport={"width": 1280, "height": 900}, service_workers="block"
            )
            page = context.new_page()
            page_errors: list[str] = []
            page.on("pageerror", lambda err: page_errors.append(str(err)))
            page.route(
                "**/*",
                lambda route: (
                    route.continue_()
                    if route.request.url.startswith((frontend_url + "/", backend_url + "/"))
                    else route.abort()
                ),
            )
            context.add_init_script(
                "if (window === window.top) localStorage.setItem('sangam-api-base', "
                f"{json.dumps(backend_url + '/api')});"
            )
            status, _ = _api(
                backend_url,
                "/api/auth/register",
                {"username": "p320probe", "password": "Probe-Test-Password-123"},
            )
            assert status in (200, 201), f"register failed: {status}"
            page.goto(frontend_url, wait_until="domcontentloaded", timeout=60000)
            _ensure_logged_in(page, frontend_url)

            # ============ Open Create -> Writing Studio -> Writing polish
            print("CHECK 1: Create -> Writing Studio opens, polish panel renders")
            page.evaluate(
                "async () => { const {openToolTab} = await import('/js/features/tabs/tabs.js');"
                " openToolTab('create'); }"
            )
            page.locator('[data-create-more]').click()  # P7-UI-2 grouped lane
            expect(page.locator('[data-createsub="writing"]')).to_be_visible(timeout=15000)
            page.locator('[data-createsub="writing"]').click()
            expect(page.locator("[data-ws-polish-input]")).to_be_visible(timeout=15000)
            print("PASS check 1: polish panel renders")

            # ============ Check 2: run the check on planted errors
            print("CHECK 2: check finds the 5 planted errors with underlines")
            page.locator("[data-ws-polish-input]").fill(PLANTED)
            page.locator("[data-ws-polish-run]").click()
            expect(page.locator("[data-ws-polish-status]")).to_have_text(
                "Found 5 suggestions (5 fixes, 0 to review).", timeout=15000
            )
            expect(page.locator(".polish-underline")).to_have_count(5, timeout=15000)
            expect(page.locator(".polish-suggestion")).to_have_count(5)
            expect(page.locator("[data-ws-polish-list]")).to_contain_text("Repeated word")
            expect(page.locator("[data-ws-polish-list]")).to_contain_text("Did you mean 'The'?")
            print("PASS check 2: 5 underlines + 5 suggestions render")

            # ============ Check 3: accept the repeated-word fix
            print("CHECK 3: accept applies exactly that fix to the document")
            page.locator("[data-polish-accept]").first.click()
            expect(page.locator("[data-ws-polish-input]")).to_have_value(
                ACCEPT_ONE, timeout=15000
            )
            expect(page.locator(".polish-underline")).to_have_count(4, timeout=15000)
            expect(page.locator("[data-ws-polish-list]")).not_to_contain_text("Repeated word")
            expect(page.locator("[data-ws-polish-list]")).to_contain_text("Did you mean 'The'?")
            print("PASS check 3: textarea is exactly the accepted fix; typo still listed")

            # ============ Check 4: reject the typo suggestion
            print("CHECK 4: reject leaves the text unchanged and dismisses it")
            page.locator("[data-polish-reject]").first.click()
            expect(page.locator("[data-ws-polish-input]")).to_have_value(ACCEPT_ONE)
            expect(page.locator(".polish-suggestion")).to_have_count(3)
            expect(page.locator("[data-ws-polish-list]")).not_to_contain_text("Did you mean 'The'?")
            expect(page.locator("[data-ws-polish-list]")).to_contain_text("Use 'an' before 'apple'.")
            expect(page.locator("[data-ws-polish-list]")).to_contain_text("Drop 'more/most'")
            print("PASS check 4: reject left the text unchanged; 3 suggestions remain")

            page.screenshot(path=str(ARTIFACTS / "writing-polish.png"))
            assert not page_errors, f"page errors: {page_errors}"
            print("PASS: all P3-20 probe checks passed, 0 page errors")
            return 0
        finally:
            browser.close()


if __name__ == "__main__":
    raise SystemExit(main())
