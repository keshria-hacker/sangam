"""Standalone browser probe for batch P3-56 (reuse ladder + review/audit/debt).

Drives the P3-56 surfaces end to end in the REAL browser against a
fresh scratch DB with the mock provider (no live keys, no user data):

1. the debt endpoint lists a planted `shortcut:` comment;
2. a Code Agent run with the ladder on (lite) records rung 2 in the
   run log — the task names a symbol that already exists in the
   seeded workspace;
3. a ponytail-review run via the UI yields a `review` step carrying
   the ponytail shape (visible in the run log — the P3-37 review
   step previously had no runlog branch and was invisible);
4. the debt ledger in the Code Agent tab lists the planted comment
   and its Resolve action prefills the task box with the fix task;
5. 0 page errors throughout.

Run:
    .venv-linux/bin/python -u tests/e2e/probe_p3_56_ponytail.py
Screenshots + backend logs land in test-results/p3-56-probe/ (internal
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
ARTIFACTS = ROOT / "test-results" / "p3-56-probe"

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
    page.locator("#authUsername").fill("p356probe")
    page.locator("#authPassword").fill("Probe-Test-Password-123")
    page.locator("#authSubmit").click()
    expect(page.locator("#authOverlay")).to_have_class(
        re.compile("hidden"), timeout=30000)
    expect(page.locator("#messageInput")).to_be_visible(timeout=30000)


def _open_code_agent(page):
    page.evaluate(
        "async () => { const {openToolTab} = await import('/js/features/tabs/tabs.js');"
        " openToolTab('work.code'); }")
    expect(page.locator("#caTask")).to_be_visible(timeout=15000)


def _run_code_agent(page, task, approve=True, ponytail=None, mode=None):
    """Open the Code tab, set the run options, fill the task and run it,
    approving a write if asked."""
    _open_code_agent(page)
    if ponytail is not None:
        page.locator("#caPonytail").select_option(ponytail)
    if mode is not None:
        page.locator("#caMode").select_option(mode)
    page.locator("#caTask").fill(task)
    page.locator("#caRun").click()
    log = page.locator("#caLog")
    if approve:
        approve_btn = log.locator('[data-approve="1"]')
        try:
            approve_btn.wait_for(state="visible", timeout=30000)
            approve_btn.click()
            expect(log.locator('[role="status"]', has_text="Approved")).to_be_visible(timeout=15000)
        except Exception:  # noqa: BLE001 — no approval gate on this run
            pass
    return log


def main() -> int:
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="sangam-p356-") as temporary:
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
        (code_workspace / "probe").mkdir(parents=True)
        # Seeded workspace: the symbol the ladder pre-check must find,
        # plus a planted shortcut-debt comment.
        (code_workspace / "probe" / "helpers.py").write_text(
            "def format_review_finding(severity, check, what):\n"
            "    return {}\n", encoding="utf-8")
        (code_workspace / "probe" / "debt.py").write_text(
            "# shortcut: 100 lines, upgrade when the helper grows\n"
            "x = 1\n", encoding="utf-8")
        backend_cwd = snapshot / "backend-cwd"
        backend_cwd.mkdir()
        env = {k: v for k, v in os.environ.items() if k.upper() in {
            "PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "USERPROFILE",
            "APPDATA", "LOCALAPPDATA", "HOME"}}
        env.update(
            TEST_MODE="1", SANGAM_MOCK_PROVIDER="1", PYTHONUNBUFFERED="1",
            PYTHONPATH=str(snapshot / "mainfiles"),
            MASTER_KEY=Fernet.generate_key().decode(),
            DATABASE_URL=f"sqlite+aiosqlite:///{snapshot}/p356-probe.db",
            ALLOWED_ORIGINS=json.dumps([frontend_url, frontend_alias]),
            FEATURE_MCP="false",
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
                "username": "p356probe", "password": "Probe-Test-Password-123"})
            assert status in (200, 201), f"register failed: {status}"
            page.goto(frontend_url, wait_until="domcontentloaded", timeout=60000)
            _ensure_logged_in(page)
            token = page.evaluate(
                "() => localStorage.getItem('sangam-access-token')")
            assert token, "no UI session token in localStorage"

            # ---- Check 1: debt endpoint lists the planted shortcut
            print("CHECK 1: GET /api/code-agent/debt lists the planted shortcut")
            status, debt = _api(backend_url, "/api/code-agent/debt", token=token)
            assert status == 200, f"debt failed: {status}"
            assert debt["count"] == 1, debt
            assert debt["items"][0]["file"] == "probe/debt.py", debt
            assert debt["items"][0]["ceiling"] == "100 lines", debt
            assert "probe/debt.py:1" in debt["items"][0]["resolve_task"], debt
            print("  debt endpoint: probe/debt.py, ceiling 100 lines, resolve task present")

            # ---- Check 2: ladder-on run records rung 2 in the run log
            print("CHECK 2: Code Agent run with ladder lite records rung 2")
            task = (
                "Use format_review_finding from probe/helpers.py to add a review note.\n"
                "```json\n"
                '{"tool": "write_file", "arguments": {"path": "probe/note.py", '
                '"content": "# review note\\n"}}'
                "\n```\n")
            log = _run_code_agent(page, task, ponytail="lite")
            expect(log).to_contain_text("Reuse ladder", timeout=30000)
            expect(log).to_contain_text("rung 2", timeout=5000)
            expect(log).to_contain_text("format_review_finding", timeout=5000)
            expect(log).to_contain_text("Task complete.", timeout=30000)
            expect(page.locator("[data-ca-phase]")).to_have_text("Done", timeout=15000)
            print("  run log shows the recorded rung 2 with the existing-code evidence")

            # ---- Check 3: ponytail-review run yields a visible review step
            print("CHECK 3: ponytail-review run shows the structured review step")
            log = _run_code_agent(
                page, "Review probe/helpers.py", approve=False,
                mode="ponytail-review")
            expect(log).to_contain_text("Ponytail review", timeout=30000)
            expect(page.locator("[data-ca-phase]")).to_have_text("Done", timeout=15000)
            print("  review step rendered in the run log (ponytail shape)")

            # ---- Check 4: debt ledger in the UI + resolve prefills the task
            print("CHECK 4: debt ledger in the Code Agent tab")
            _open_code_agent(page)
            page.locator("#caDebtLoad").click()
            debt_list = page.locator("[data-debt-list]")
            expect(debt_list).to_contain_text("probe/debt.py:1", timeout=15000)
            expect(debt_list).to_contain_text("100 lines", timeout=5000)
            expect(page.locator("#caDebtStatus")).to_contain_text(
                "1 shortcut", timeout=5000)
            debt_list.locator(".ca-debt-row button", has_text="Resolve").first.click()
            expect(page.locator("#caTask")).to_have_value(
                re.compile(r"probe/debt\.py:1"), timeout=5000)
            print("  ledger lists the planted comment; Resolve prefills the fix task")

            page.screenshot(path=str(ARTIFACTS / "ponytail.png"))
            assert not page_errors, f"page errors: {page_errors}"
            print("PASS: all P3-56 probe checks passed")
            return 0
        finally:
            browser.close()


if __name__ == "__main__":
    raise SystemExit(main())
