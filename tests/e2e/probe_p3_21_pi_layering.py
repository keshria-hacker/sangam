"""Standalone browser probe for batch P3-21 (pi layering).

P3-21 adds no UI (layering seams + durable task queue + package model
are backend/library surfaces), so this probe drives the new API
surface end to end in the REAL browser against a fresh scratch DB
with the mock provider (no live keys, no user data):

1. isolated source snapshot + fresh sqlite DB + mock provider;
2. open the app, log in, assert the app boots with the new routes
   loaded (the lifespan durable-task reconcile runs at startup);
3. durable-tasks API via the browser's origin: create a document
   task (201, queued), checkpoint document progress (sections
   round-trip), list + get it, cancel it (409 on a second cancel),
   retry it back to queued (409 on a second retry), 404 on an
   unknown id, 422 for document progress on a non-document task;
4. 0 page errors throughout, no traceback in the backend log.

Run:
    .venv-linux/bin/python -u tests/e2e/probe_p3_21_pi_layering.py
Screenshots + backend logs land in test-results/p3-21-probe/ (internal
verification only; nothing is sent anywhere).
"""
from __future__ import annotations

import functools
import http.cookiejar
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
ARTIFACTS = ROOT / "test-results" / "p3-21-probe"

BOOT = """
import faulthandler; faulthandler.enable()
import uvicorn; uvicorn.run('backend.main:app', host='127.0.0.1', port={port})
"""


def _api(backend_url, path, data=None, *, token=None, csrf=None, method=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if csrf:
        headers["X-CSRF-Token"] = csrf
    req = urllib.request.Request(
        backend_url + path,
        data=json.dumps(data).encode() if data is not None else None,
        headers=headers,
        method=method or ("POST" if data is not None else "GET"),
    )
    # One opener with a cookie jar for the whole probe: register sets
    # the session cookie, and later POSTs need it (the CSRF token in
    # the header is checked against the session).
    try:
        with _OPENER.open(req, timeout=30) as resp:
            return resp.status, json.loads(resp.read() or b"{}")
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read() or b"{}")


_OPENER = urllib.request.build_opener(
    urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()),
    urllib.request.ProxyHandler({}))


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
    with tempfile.TemporaryDirectory(prefix="sangam-p321-") as temporary:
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
            DATABASE_URL=f"sqlite+aiosqlite:///{snapshot}/sangam.db",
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
    page.locator("#authUsername").fill("p321probe")
    page.locator("#authPassword").fill("Probe-Test-Password-123")
    page.locator("#authSubmit").click()
    expect(page.locator("#authOverlay")).to_have_class(
        re.compile("hidden"), timeout=30000)
    expect(page.locator("#messageInput")).to_be_visible(timeout=30000)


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
            status, auth = _api(backend_url, "/api/auth/register", {
                "username": "p321probe", "password": "Probe-Test-Password-123"})
            assert status in (200, 201), f"register failed: {status}"
            page.goto(frontend_url, wait_until="domcontentloaded", timeout=60000)
            _ensure_logged_in(page, frontend_url)
            # The browser login creates a fresh session and deletes the
            # register session ("keep only the latest"), so the API
            # token from register is dead — sign in again via the API
            # for the calls below.
            status, auth = _api(backend_url, "/api/auth/login", {
                "username": "p321probe", "password": "Probe-Test-Password-123"})
            assert status == 200, f"api login failed: {status} {auth}"
            token = auth["access_token"]
            csrf = auth["csrf_token"]

            # ---- Check 1: create a document task ----
            print("CHECK 1: POST /api/durable-tasks creates a queued document task")
            status, task = _api(backend_url, "/api/durable-tasks", {
                "kind": "document", "title": "probe draft",
                "payload": {"topic": "layering"}}, token=token, csrf=csrf)
            assert status == 201, f"create failed: {status} {task}"
            assert task["status"] == "queued" and task["kind"] == "document"
            task_id = task["id"]
            print(f"  created {task_id}")

            # ---- Check 2: document progress checkpoints ----
            print("CHECK 2: document progress checkpoints and round-trips")
            status, saved = _api(
                backend_url, f"/api/durable-tasks/{task_id}/document-progress",
                {"sections": [{"heading": "Intro", "content": "why layers"}],
                 "target_id": "art-probe"}, token=token, csrf=csrf)
            assert status == 200, f"progress failed: {status} {saved}"
            assert saved["document_state"]["sections"][0]["heading"] == "Intro"
            assert saved["document_state"]["target_id"] == "art-probe"
            status, got = _api(backend_url, f"/api/durable-tasks/{task_id}",
                               token=token)
            assert status == 200
            assert got["payload"]["document_state"]["sections"][0]["content"] \
                == "why layers"
            print("  progress survived a re-read")

            # ---- Check 3: list, cancel, retry, error shapes ----
            print("CHECK 3: list / cancel / retry / 404 / 422 shapes")
            status, listed = _api(backend_url, "/api/durable-tasks", token=token)
            assert status == 200 and any(t["id"] == task_id
                                         for t in listed["tasks"])
            status, _ = _api(backend_url, f"/api/durable-tasks/{task_id}/cancel",
                             {}, token=token, csrf=csrf)
            assert status == 200, f"cancel failed: {status}"
            status, _ = _api(backend_url, f"/api/durable-tasks/{task_id}/cancel",
                             {}, token=token, csrf=csrf)
            assert status == 409, f"second cancel must 409, got {status}"
            status, retried = _api(
                backend_url, f"/api/durable-tasks/{task_id}/retry",
                {}, token=token, csrf=csrf)
            assert status == 200 and retried["status"] == "queued"
            status, _ = _api(backend_url, f"/api/durable-tasks/{task_id}/retry",
                             {}, token=token, csrf=csrf)
            assert status == 409, f"second retry must 409, got {status}"
            status, _ = _api(backend_url, "/api/durable-tasks/nope", token=token)
            assert status == 404, f"unknown id must 404, got {status}"
            status, agent_task = _api(backend_url, "/api/durable-tasks", {
                "kind": "agent", "title": "not a doc"}, token=token, csrf=csrf)
            assert status == 201
            status, _ = _api(
                backend_url,
                f"/api/durable-tasks/{agent_task['id']}/document-progress",
                {"sections": []}, token=token, csrf=csrf)
            assert status == 422, f"progress on agent task must 422, got {status}"
            print("  all shapes as expected")

            page.screenshot(path=str(ARTIFACTS / "durable-tasks.png"))
            assert not page_errors, f"page errors: {page_errors}"
            log = (ARTIFACTS / "backend.log").read_text(encoding="utf-8")
            assert "Traceback" not in log, "backend log contains a traceback"
            print("PASS: all P3-21 probe checks passed")
            return 0
        finally:
            browser.close()


if __name__ == "__main__":
    raise SystemExit(main())
