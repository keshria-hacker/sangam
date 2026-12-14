"""Standalone browser probe for batch P3-37 (ECC enforced-loop mechanisms).

Drives the P3-37 layer end to end in the REAL browser against a
fresh scratch DB with the mock provider (no live keys, no user data,
no live network):

1. isolated source snapshot + fresh sqlite DB + mock provider;
2. review verdict visible on a run: a run seeded with a recorded
   fresh-context review (verdict block) shows "Fresh-context review:
   block" in its run detail;
3. remember step stores a lesson: a run seeded with an error step
   and a "Learning:" line — clicking "Remember lessons" in its run
   detail stores the lessons, which then appear in Knowledge >
   Learnings;
4. shield blocks a planted secret: POST /code-agent/run with
   preflight on and a planted API key in the task is refused before
   any model call ("Pre-flight scan blocked"), the secret value
   never appears in the response, and the run is recorded as errored;
5. 0 page errors.

Run:
    .venv-linux/bin/python -u tests/e2e/probe_p3_37_ecc_enforced_loop.py
Screenshots + backend logs land in test-results/p3-37-probe/ (internal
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
ARTIFACTS = ROOT / "test-results" / "p3-37-probe"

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

PLANTED_SECRET = 'api_key = "sk-proj-abcdefghij1234567890abcd"'
PLANTED_SECRET_VALUE = "sk-proj-abcdefghij1234567890abcd"


def _api(backend_url, path, data=None, token=None, method=None):
    req = urllib.request.Request(
        backend_url + path,
        data=json.dumps(data).encode() if data is not None else None,
        headers={"Content-Type": "application/json",
                 **({"Authorization": f"Bearer {token}"} if token else {})},
        method=method or ("POST" if data is not None else "GET"),
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(req, timeout=60) as resp:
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
    with tempfile.TemporaryDirectory(prefix="sangam-p337-") as temporary:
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
            FEATURE_ANALYTICS="true",
            OLLAMA_AUTO_START="false",
            VOICE_TTS_ENGINE="none", VOICE_STT_ENGINE="none",
            IMAGE_GEN_ENGINE="auto",
            SANGAM_LEARNINGS_DIR=str(snapshot / "learnings"),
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
    page.locator("#authUsername").fill("p337probe")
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


def _open_run_detail(page, run_id):
    _open_tab(page, "work.activity", "#runHistory")
    page.locator("#runsRefresh").click()
    details_el = page.locator(f"[data-run-detail='{run_id}']")
    expect(details_el).to_be_visible(timeout=30000)
    details_el.locator("summary").click()
    body = details_el.locator("[data-run-detail-body]")
    expect(body).to_be_visible(timeout=30000)
    return body


def api_get(page, path):
    return page.evaluate(
        "async (p) => { const {apiGet} = await import('/js/shared/http.js');"
        " return await (await apiGet(p)).json(); }", path)


def api_post(page, path, data):
    return page.evaluate(
        "async ([p, d]) => { const {apiPost} = await import('/js/shared/http.js');"
        " return await (await apiPost(p, d)).json(); }", [path, data])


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
            status, reg = _api(backend_url, "/api/auth/register", {
                "username": "p337probe", "password": "Probe-Test-Password-123"})
            assert status in (200, 201), f"register failed: {status}"
            # NOTE: the register token is NOT reused below — the UI
            # login creates a fresh session and revokes it, so all
            # seeding goes through the page's authenticated fetch.
            page.goto(frontend_url, wait_until="domcontentloaded", timeout=60000)
            _ensure_logged_in(page, frontend_url)

            # ---- Check 1: review verdict visible on a run ----
            print("CHECK 1: fresh-context review verdict visible on a run")
            seeded = api_post(page, "/runs", {
                "kind": "code-agent", "title": "Add a farewell helper",
                "model": "mock::smoke-test", "status": "done", "steps": [
                    {"kind": "tool_call", "tool": "edit_file",
                     "content": 'edit_file({"path": "greet.py"})',
                     "tool_args": {"path": "greet.py"}},
                    {"kind": "done", "content": "Implemented farewell()."},
                    {"kind": "review",
                     "content": "Fresh-context review: block — 1 blocking finding(s)\n"
                                "- critical: greet(None) now raises.",
                     "tool_args": {"verdict": "block",
                                   "findings": [{"severity": "critical",
                                                 "text": "greet(None) now raises."}],
                                   "reviewer": "fresh-context"}},
                ]})
            reviewed_id = seeded["id"]
            print(f"  seeded reviewed run: {reviewed_id}")
            body = _open_run_detail(page, reviewed_id)
            expect(body).to_contain_text("Fresh-context review: block", timeout=30000)
            expect(body).to_contain_text("greet(None) now raises.")
            print("  run detail shows the block verdict + finding")
            page.screenshot(path=str(ARTIFACTS / "review-verdict.png"))

            # ---- Check 2: remember step stores a lesson ----
            print("CHECK 2: remember step stores lessons from a run")
            seeded2 = api_post(page, "/runs", {
                "kind": "code-agent", "title": "Add a helper",
                "model": "mock::smoke-test", "status": "done", "steps": [
                    {"kind": "error",
                     "content": "write_file failed: permission denied on greet.py"},
                    {"kind": "answer",
                     "content": "Done.\nLearning: always use workspace-relative paths."},
                ]})
            remember_id = seeded2["id"]
            print(f"  seeded run for remember: {remember_id}")
            body2 = _open_run_detail(page, remember_id)
            remember_btn = body2.locator("[data-run-remember]")
            expect(remember_btn).to_be_visible(timeout=30000)
            remember_btn.click()
            deadline = time.monotonic() + 30
            stored = []
            while time.monotonic() < deadline:
                stored = api_get(page, "/learnings").get("learnings", [])
                if len(stored) >= 2:
                    break
                time.sleep(0.5)
            assert len(stored) == 2, f"expected 2 stored lessons, got: {stored}"
            assert all(item.get("source") == f"run:{remember_id}" for item in stored)
            print(f"  stored {len(stored)} lessons for run {remember_id}")
            _open_tab(page, "knowledge", "[data-knsection=\"learnings\"]")
            learnings_tab = page.locator("[data-knsection=\"learnings\"]")
            learnings_tab.click()
            expect(page.locator("body")).to_contain_text(
                "workspace-relative paths", timeout=30000)
            print("  lesson visible in Knowledge > Learnings")
            page.screenshot(path=str(ARTIFACTS / "remembered-lesson.png"))

            # ---- Check 3: shield blocks a planted secret ----
            print("CHECK 3: pre-flight scan blocks a planted secret")
            sse = page.evaluate(
                "async (body) => {"
                " const {getApiBaseUrl, buildAuthHeaders} ="
                " await import('/js/shared/http.js');"
                " const resp = await fetch(`${getApiBaseUrl()}/code-agent/run`,"
                " {method: 'POST',"
                " headers: {'Content-Type': 'application/json', ...buildAuthHeaders()},"
                " body: JSON.stringify(body)});"
                " return {status: resp.status, text: await resp.text()}; }",
                {"task": f"Call the API with {PLANTED_SECRET}",
                 "model": "mock::smoke-test", "preflight": True})
            status, sse_text = sse["status"], sse["text"]
            assert status == 200, f"code-agent run failed: {status}"
            assert "Pre-flight scan blocked" in sse_text, sse_text[:500]
            assert PLANTED_SECRET_VALUE not in sse_text, "secret leaked into the response"
            print("  run refused before any model call; secret not in the response")
            runs = api_get(page, "/runs?limit=10").get("runs", [])
            errored = [r for r in runs if r.get("status") == "error"]
            assert errored, f"no errored run recorded: {runs}"
            blocked_id = errored[0]["id"]
            print(f"  blocked run recorded as error: {blocked_id}")
            body3 = _open_run_detail(page, blocked_id)
            expect(body3).to_contain_text("Pre-flight scan blocked", timeout=30000)
            print("  run detail shows the pre-flight block")
            page.screenshot(path=str(ARTIFACTS / "preflight-block.png"))

            assert not page_errors, f"page errors: {page_errors}"
            print("PASS: all P3-37 probe checks passed")
            return 0
        finally:
            browser.close()


if __name__ == "__main__":
    raise SystemExit(main())
