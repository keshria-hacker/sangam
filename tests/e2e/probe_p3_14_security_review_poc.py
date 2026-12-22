"""Standalone browser probe for batch P3-14 (PoC-validated security review).

Drives the P3-14 surfaces end to end in the REAL browser against a fresh
scratch DB with the mock provider (no live keys, no user data):

1. isolated source snapshot + fresh sqlite DB + mock provider;
2. open Dev & QA (Work › Dev & QA) — the Security review section renders
   the PoC-validated review button;
3. paste code containing a planted SQL injection + a hardcoded secret,
   run the PoC-validated review, and assert: the SQLi renders as a
   VALIDATED finding with CVSS 9.8 + OWASP A03:2021 + PoC output +
   suggested fix patch, while the secret renders as an UNVALIDATED
   candidate with its reason (never exercised);
4. the security-review team template is listed via the API;
5. 0 page errors throughout.

Run:
    .venv-linux/bin/python -u tests/e2e/probe_p3_14_security_review_poc.py
Screenshots + backend logs land in test-results/p3-14-probe/ (internal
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
ARTIFACTS = ROOT / "test-results" / "p3-14-probe"

# Planted bad code: a string-built SQL query (must VALIDATE — the PoC
# runs it against a throwaway SQLite DB) and a hardcoded secret (must
# stay UNVALIDATED — a PoC would need to use the secret — and its
# evidence must be redacted in the rendered page).
PLANTED_CODE = (
    "def get_user(name):\n"
    "    q = f\"SELECT * FROM users WHERE name = '{name}'\"\n"
    "    return cursor.execute(q).fetchall()\n"
    'api_key = "AKIAIOSFOD' + 'NN7EXAMPLE"\n'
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
        headers={"Content-Type": "application/json",
                 **({"Authorization": f"Bearer {token}"} if token else {})},
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(req, timeout=30) as resp:
        return resp.status, json.loads(resp.read() or b"{}")


class Backend:
    def __init__(self, port, env, backend_cwd):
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


def _ensure_logged_in(page):
    try:
        page.locator("#authUsername").wait_for(state="visible", timeout=3000)
    except Exception:  # noqa: BLE001 — no login form; session restoring
        page.wait_for_selector("#authOverlay.hidden", state="attached", timeout=30000)
        expect(page.locator("#messageInput")).to_be_visible(timeout=30000)
        return
    page.locator("#authUsername").fill("p314probe")
    page.locator("#authPassword").fill("Probe-Test-Password-123")
    page.locator("#authSubmit").click()
    expect(page.locator("#authOverlay")).to_have_class(
        re.compile("hidden"), timeout=30000)
    expect(page.locator("#messageInput")).to_be_visible(timeout=30000)


def main() -> int:
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="sangam-p314-") as temporary:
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
            DATABASE_URL=f"sqlite+aiosqlite:///{snapshot}/backend.db",
            ALLOWED_ORIGINS=json.dumps([frontend_url, frontend_alias]),
            FEATURE_MCP="false", FEATURE_LEARNING="true",
            OLLAMA_AUTO_START="false",
            VOICE_TTS_ENGINE="none", VOICE_STT_ENGINE="none",
            IMAGE_GEN_ENGINE="none",
            WORKSPACE_ROOT=str(code_workspace))
        backend = Backend(port, env, backend_cwd)
        try:
            backend.start("backend.log")
            return _probe(frontend_url, backend_url, backend)
        finally:
            backend.stop()
            frontend.shutdown()
            frontend.server_close()


def _probe(frontend_url, backend_url, backend) -> int:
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
                "username": "p314probe", "password": "Probe-Test-Password-123"})
            assert status in (200, 201), f"register failed: {status}"
            page.goto(frontend_url, wait_until="domcontentloaded", timeout=60000)
            _ensure_logged_in(page)

            # ---- Check 1: Dev & QA renders the PoC-validated review button
            print("CHECK 1: Dev & QA renders Security review + PoC button")
            page.evaluate(
                "async (t) => { const {openToolTab} = await import('/js/features/tabs/tabs.js');"
                " openToolTab(t); }", "work.devqa")
            expect(page.locator("#dqSecCode")).to_be_visible(timeout=15000)
            expect(page.locator("#dqSecPocBtn")).to_be_visible(timeout=15000)
            print("  Security review section + PoC-validated review button visible")

            # ---- Check 2: PoC review validates the planted SQLi, leaves
            # the secret unvalidated
            print("CHECK 2: PoC-validated review of planted SQLi + secret")
            page.locator("#dqSecCode").fill(PLANTED_CODE)
            expect(page.locator("#dqSecPocBtn")).to_be_enabled(timeout=5000)
            page.locator("#dqSecPocBtn").click()
            sec_out = page.locator("#dqSecOut")
            expect(sec_out).to_contain_text("injection-sql", timeout=30000)
            expect(sec_out).to_contain_text("9.8", timeout=5000)
            expect(sec_out).to_contain_text("A03:2021", timeout=5000)
            expect(sec_out).to_contain_text("Injection", timeout=5000)
            expect(sec_out).to_contain_text("rows returned: 2 of 2", timeout=5000)
            expect(sec_out).to_contain_text("Suggested fix", timeout=5000)
            expect(sec_out).to_contain_text("Unvalidated candidates", timeout=5000)
            expect(sec_out).to_contain_text("secret-api_key_assignment", timeout=5000)
            expect(sec_out).to_contain_text("recon", timeout=5000)
            expect(page.locator("#dqSecStatus")).to_contain_text(
                "PoC review complete: 1 validated, 2 unvalidated", timeout=5000)
            body_text = page.locator("body").inner_text()
            assert "AKIAIOSFOD" + "NN7EXAMPLE" not in body_text, (
                "planted secret leaked into the rendered page")
            print("  SQLi validated (CVSS 9.8, A03, PoC output, fix patch); "
                  "secret unvalidated with reason; secret never rendered")

            # ---- Check 3: security-review team template via the API
            print("CHECK 3: security-review team template")
            status, login = _api(backend_url, "/api/auth/login", {
                "username": "p314probe",
                "password": "Probe-Test-Password-123"})
            assert status == 200, f"login failed: {status}"
            token = login["access_token"]
            status, team = _api(backend_url,
                                "/api/team-templates/security-review",
                                token=token)
            assert status == 200, f"team template failed: {status}"
            assert [m["slug"] for m in team["members"]] == [
                "security-reviewer", "threat-modeller", "secrets-auditor",
                "test-engineer", "code-reviewer"], team
            print("  security-review team template lists its 5 members")

            page.screenshot(path=str(ARTIFACTS / "security-review-poc.png"))
            assert not page_errors, f"page errors: {page_errors}"
            print("PASS: all P3-14 probe checks passed")
            return 0
        finally:
            browser.close()


if __name__ == "__main__":
    raise SystemExit(main())
