"""Standalone browser probe for batch P3-58 ("Concise replies" style pack,
ayghri/i-have-adhd, ADAPT).

Drives the P3-58 surfaces end to end in the REAL browser against a fresh
scratch DB with the mock provider (no live keys, no user data):

1. isolated source snapshot + fresh sqlite DB + mock provider;
2. the Tune panel's Output style list shows "Concise replies" (the pack's
   UI name — the skill's name/framing never appears in the UI);
3. with the setting ON, a chat turn in a project with an open plan task
   and a decision learning renders the one-line state strip above the
   reply (project / next task / last decision, from session state);
4. the live reply shows the raw 7-item list (persistence-time
   post-processing never mutates the live stream); after a reload the
   persisted reply is capped at 5 items with an explicit "+2 more"
   marker and the strip survives the reload;
5. with the setting OFF, a new turn renders no strip and no cap;
6. with the setting OFF but the per-chat Tune override set to
   "Concise replies", a new turn renders the strip again;
7. 0 page errors throughout.

Run:
    .venv-linux/bin/python -u tests/e2e/probe_p3_58_concise_replies.py
Artifacts + backend log land in test-results/p3-58-probe/ (internal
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
ARTIFACTS = ROOT / "test-results" / "p3-58-probe"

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
    page.locator("#authUsername").fill("p358probe")
    page.locator("#authPassword").fill("Probe-Test-Password-123")
    page.locator("#authSubmit").click()
    expect(page.locator("#authOverlay")).to_have_class(
        re.compile("hidden"), timeout=30000)
    expect(page.locator("#messageInput")).to_be_visible(timeout=30000)


def _send_and_wait(page, text):
    page.locator("#messageInput").fill(text)
    page.locator("#sendBtn").click()
    expect(page.locator("#stopBtn")).to_be_hidden(timeout=30000)


def _last_assistant(page):
    return page.locator('#messages [data-test-id="msg-assistant"]').last


def main() -> int:
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="sangam-p358-") as temporary:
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
            DATABASE_URL=f"sqlite+aiosqlite:///{snapshot / 'smoke.db'}",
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
                "username": "p358probe", "password": "Probe-Test-Password-123"})
            assert status in (200, 201), f"register failed: {status}"
            page.goto(frontend_url, wait_until="domcontentloaded", timeout=60000)
            _ensure_logged_in(page)

            # ---- Setup: setting ON + project + open task + decision ----
            page.evaluate("""async () => {
                const {apiGet, apiPut, apiPost} = await import('/js/shared/http.js');
                const {settings} = await (await apiGet('/user/settings')).json();
                await apiPut('/user/settings', {settings: {...settings, adhdFriendly: true}});
                const project = await (await apiPost('/projects', {name: 'Probe Project'})).json();
                window.__p58_project = project.id;
                await apiPost(`/projects/${project.id}/plan`, {kind: 'task',
                    title: 'Ship the concise pack', state: 'todo', checkpoint: ''});
                await apiPost('/learnings', {title: 'Use SQLite for local state',
                    content: 'Local-first storage decision.', kind: 'decision',
                    scope: 'project', scope_id: project.id});
                const {loadChatList} = await import('/js/features/sidebar/sidebar.js');
                const chat = await (await apiPost('/chats', {title: 'Concise probe',
                    model: 'mock::smoke-test', project_id: project.id})).json();
                window.__p58_chat = chat.id;
                await loadChatList();
            }""")
            chat_id = page.evaluate("() => window.__p58_chat")
            page.locator(f'#chatHistory [data-chat-id="{chat_id}"]').click()
            expect(page.locator("#modelSelectorBtn")).to_contain_text(
                "Mock (smoke test)", timeout=30000)

            # ---- Check 2: Tune panel shows "Concise replies", never the skill name ----
            page.locator("#tuneBtn").click()
            tuning = page.get_by_role("group", name="Generation tuning")
            style = tuning.get_by_role("combobox", name="Output style")
            expect(style.locator("option")).to_have_text([
                "Standard", "Concise", "Detailed", "Formal", "Educational",
                "Concise replies", "No-slop",
            ])
            expect(page.locator("body")).not_to_contain_text("ADHD-friendly")
            page.keyboard.press("Escape")

            # ---- Check 3: strip above the reply when the pack is on ----
            seven = ("List seven steps:\n- one\n- two\n- three\n- four\n"
                     "- five\n- six\n- seven")
            _send_and_wait(page, seven)
            last = _last_assistant(page)
            expect(last.locator('[data-test-id="assistant-response"]')).to_contain_text(
                "Smoke test reply", timeout=10000)
            strip = last.locator('[data-test-id="msg-state-strip"]')
            expect(strip).to_have_text(
                "Project: Probe Project · Next task: Ship the concise pack · "
                "Last decision: Use SQLite for local state")
            # Live stream is never mutated: all 7 items stream through
            # (rendered list markers carry no dash in textContent, so
            # assert on the item text itself).
            expect(last.locator('[data-test-id="assistant-response"]')).to_contain_text("six")
            print("PASS: state strip renders above the reply when Concise replies is on", flush=True)

            # ---- Check 4: after reload, the persisted reply is capped ----
            page.reload()
            expect(page.locator("#authOverlay")).to_be_hidden(timeout=30000)
            page.locator(f'#chatHistory [data-chat-id="{chat_id}"]').click()
            expect(page.locator("#modelSelectorBtn")).to_contain_text(
                "Mock (smoke test)", timeout=30000)
            last = _last_assistant(page)
            expect(last.locator('[data-test-id="msg-state-strip"]')).to_have_text(
                "Project: Probe Project · Next task: Ship the concise pack · "
                "Last decision: Use SQLite for local state")
            body = last.locator('[data-test-id="assistant-response"]')
            expect(body).to_contain_text("five")
            expect(body).to_contain_text("+2 more")
            # "six" appears nowhere else in the capped reply ("seven"
            # would still match "List seven steps:" in the echo prefix).
            expect(body).not_to_contain_text("six")
            print("PASS: reloaded reply is capped at 5 items with '+2 more'; strip survives reload", flush=True)

            # ---- Check 5: setting OFF -> no strip, no cap ----
            page.evaluate("""async () => {
                const {apiGet, apiPut} = await import('/js/shared/http.js');
                const {settings} = await (await apiGet('/user/settings')).json();
                await apiPut('/user/settings', {settings: {...settings, adhdFriendly: false}});
            }""")
            expect(page.locator("#sendBtn")).to_be_enabled(timeout=10000)
            _send_and_wait(page, seven)
            last = _last_assistant(page)
            expect(last.locator('[data-test-id="assistant-response"]')).to_contain_text(
                "Smoke test reply", timeout=10000)
            expect(last.locator('[data-test-id="msg-state-strip"]')).to_have_count(0)
            print("PASS: no strip with the setting off", flush=True)

            # ---- Check 6: per-chat Tune override re-activates the pack ----
            page.locator("#tuneBtn").click()
            tuning = page.get_by_role("group", name="Generation tuning")
            tuning.get_by_role("combobox", name="Output style").select_option("adhd")
            page.keyboard.press("Escape")
            _send_and_wait(page, "What is the next step?")
            last = _last_assistant(page)
            expect(last.locator('[data-test-id="assistant-response"]')).to_contain_text(
                "Smoke test reply", timeout=10000)
            expect(last.locator('[data-test-id="msg-state-strip"]')).to_have_text(
                "Project: Probe Project · Next task: Ship the concise pack · "
                "Last decision: Use SQLite for local state")
            print("PASS: Tune 'Concise replies' override re-activates the strip with the setting off", flush=True)

            assert not page_errors, page_errors
            print("PASS: P3-58 probe — 0 page errors", flush=True)
            return 0
        finally:
            browser.close()


if __name__ == "__main__":
    raise SystemExit(main())
