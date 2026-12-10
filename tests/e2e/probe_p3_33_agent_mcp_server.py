"""Standalone browser probe for batch P3-33 (agent as MCP server).

Drives the P3-33 surfaces end to end in the REAL browser against a
fresh scratch DB with the mock provider (no live keys, no user data):

1. isolated source snapshot + fresh sqlite DB + mock provider;
2. open the app, log in, create an agent via the API (MCP off,
   tools ["execute_code"]);
3. in the Agent Hub UI: open the agent's Edit form, turn the MCP
   toggle on, verify the endpoint URL + Claude Desktop-style client
   config snippet appear, save, and verify the card shows the MCP
   badge;
4. drive a real MCP round-trip against the running app from the
   probe (plain HTTP client, not a mock): initialize handshake,
   tools/list returns exactly ["execute_code"], tools/call
   execute_code runs real Python (print(6 * 7) -> "42");
5. verify the call landed in the tool-call journal under an
   "agent-mcp" run record (direct sqlite read of the probe DB);
6. 0 page errors throughout, no traceback in the backend log.

Run:
    .venv-linux/bin/python -u tests/e2e/probe_p3_33_agent_mcp_server.py
Screenshots + backend logs land in test-results/p3-33-probe/ (internal
verification only; nothing is sent anywhere).
"""
from __future__ import annotations

import functools
import json
import os
import re
import shutil
import socket
import sqlite3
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
ARTIFACTS = ROOT / "test-results" / "p3-33-probe"

BOOT = """
import faulthandler; faulthandler.enable()
import uvicorn; uvicorn.run('backend.main:app', host='127.0.0.1', port={port})
"""


def _api(backend_url, path, data=None, *, token=None, csrf=None,
         method=None, cookies=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if csrf:
        headers["X-CSRF-Token"] = csrf
    if cookies:
        headers["Cookie"] = cookies
    req = urllib.request.Request(
        backend_url + path,
        data=json.dumps(data).encode() if data is not None else None,
        headers=headers,
        method=method or ("POST" if data is not None else "GET"),
    )
    # A plain opener (no cookie jar): the browser owns the session
    # after login, and its cookies are passed explicitly via
    # ``cookies`` — a jar here would silently send the stale
    # pre-login session cookie and trip the CSRF check.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=30) as resp:
            return resp.status, json.loads(resp.read() or b"{}")
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read() or b"{}")


def _browser_cookies(context) -> str:
    """The browser context's cookies as one Cookie header value."""
    return "; ".join(f"{c['name']}={c['value']}" for c in context.cookies())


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
    with tempfile.TemporaryDirectory(prefix="sangam-p333-") as temporary:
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
            return _probe(frontend_url, backend_url, snapshot / "sangam.db")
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
    page.locator("#authUsername").fill("p333probe")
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


def _probe(frontend_url, backend_url, db_path) -> int:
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
                "username": "p333probe", "password": "Probe-Test-Password-123"})
            assert status in (200, 201), f"register failed: {status}"
            page.goto(frontend_url, wait_until="domcontentloaded", timeout=60000)
            _ensure_logged_in(page, frontend_url)
            # The browser now holds the live session: read its token
            # from localStorage instead of signing in again via the
            # API — a second sign-in would delete the browser's
            # session ("keep only the latest") and the Hub's own
            # fetches would 401 (the P3-21 probe can re-login because
            # it never touches the UI afterwards; this one does).
            token = page.evaluate(
                "() => localStorage.getItem('sangam-access-token')")
            assert token, "browser login left no access token"
            csrf = next((c["value"] for c in context.cookies()
                         if c["name"] == "sangam_csrf"), None)
            assert csrf, "browser login left no CSRF cookie"
            cookies = _browser_cookies(context)

            # ---- Check 1: create the agent (MCP off) via the API ----
            print("CHECK 1: create agent with MCP off")
            status, agent = _api(backend_url, "/api/agents", {
                "name": "Probe MCP Agent", "tool_names": ["execute_code"],
                "mcp_enabled": False}, token=token, csrf=csrf, cookies=cookies)
            assert status == 200, f"create agent failed: {status} {agent}"
            aid = agent["id"]
            assert agent["mcp_enabled"] is False
            print(f"  created {aid}")

            # ---- Check 2: enable MCP in the Agent Hub UI ----
            print("CHECK 2: enable MCP in the UI, endpoint + config appear")
            _open_tab(page, "work.agents", "#hubMine")
            expect(page.locator(".hub-card", has_text="Probe MCP Agent")).to_be_visible(timeout=15000)
            page.locator(".hub-card [data-act='edit']").click()
            expect(page.locator("#hubForm")).to_be_visible(timeout=15000)
            toggle = page.locator("[data-mcp-toggle]")
            expect(toggle).to_be_visible(timeout=5000)
            assert not toggle.is_checked(), "toggle must start off"
            toggle.check()
            details = page.locator("[data-mcp-details]")
            expect(details).to_be_visible(timeout=5000)
            endpoint = page.locator("[data-mcp-endpoint]").input_value()
            assert endpoint.endswith(f"/mcp/agents/{aid}"), endpoint
            assert endpoint.startswith(backend_url), endpoint
            config = page.locator("[data-mcp-config]").input_value()
            assert "mcpServers" in config and endpoint in config, config
            assert "your Sangam API token" in config
            page.locator("#hubForm button[type='submit']").click()
            expect(page.locator("[data-mcp-badge]")).to_be_visible(timeout=15000)
            print(f"  endpoint {endpoint}")

            # ---- Check 3: real MCP round-trip over HTTP ----
            print("CHECK 3: MCP initialize + tools/list + tools/call")
            mcp_path = f"/mcp/agents/{aid}"
            status, init = _api(backend_url, mcp_path, {
                "jsonrpc": "2.0", "id": 1, "method": "initialize",
                "params": {"protocolVersion": "2025-06-18",
                           "capabilities": {},
                           "clientInfo": {"name": "p333-probe", "version": "0.1"}}},
                token=token, csrf=csrf, cookies=cookies)
            assert status == 200, f"initialize failed: {status} {init}"
            assert init["result"]["protocolVersion"] == "2025-06-18"
            assert init["result"]["serverInfo"]["name"] == "sangam"
            status, listed = _api(backend_url, mcp_path, {
                "jsonrpc": "2.0", "id": 2, "method": "tools/list"},
                token=token, csrf=csrf, cookies=cookies)
            assert status == 200, f"tools/list failed: {status} {listed}"
            assert [t["name"] for t in listed["result"]["tools"]] == ["execute_code"], listed
            status, called = _api(backend_url, mcp_path, {
                "jsonrpc": "2.0", "id": 3, "method": "tools/call",
                "params": {"name": "execute_code",
                           "arguments": {"code": "print(6 * 7)",
                                         "language": "python"}}},
                token=token, csrf=csrf, cookies=cookies)
            assert status == 200, f"tools/call failed: {status} {called}"
            assert called["result"]["isError"] is False, called
            text = called["result"]["content"][0]["text"]
            assert json.loads(text)["stdout"] == "42\n", text
            print("  tools/call ran real Python: 6 * 7 = 42")

            # ---- Check 4: the call is journaled under an agent-mcp run ----
            print("CHECK 4: tool-call journal + agent-mcp run in the probe DB")
            deadline = time.monotonic() + 15
            journals = runs = []
            while time.monotonic() < deadline:
                with sqlite3.connect(f"file:{db_path}?mode=ro", uri=True) as conn:
                    journals = conn.execute(
                        "SELECT tool, status FROM tool_call_journal").fetchall()
                    runs = conn.execute(
                        "SELECT kind, status, title FROM agent_runs").fetchall()
                if journals and runs:
                    break
                time.sleep(0.5)
            assert journals == [("execute_code", "completed")], journals
            assert len(runs) == 1 and runs[0][0] == "agent-mcp", runs
            assert runs[0][1] == "done" and runs[0][2].startswith("MCP ("), runs
            print(f"  journal {journals}, run {runs[0][0]}/{runs[0][1]}")

            page.screenshot(path=str(ARTIFACTS / "agent-mcp-server.png"))
            assert not page_errors, f"page errors: {page_errors}"
            log = (ARTIFACTS / "backend.log").read_text(encoding="utf-8")
            assert "Traceback" not in log, "backend log contains a traceback"
            print("PASS: all P3-33 probe checks passed")
            return 0
        finally:
            browser.close()


if __name__ == "__main__":
    raise SystemExit(main())
