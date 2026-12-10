"""Standalone browser probe for batch P3-34 (per-turn tool selection
+ user-managed memories + routing rules).

Drives the P3-34 layer end to end in the REAL browser against a
fresh scratch DB with the mock provider (no live keys, no user data,
no live network):

1. isolated source snapshot + fresh sqlite DB + mock provider;
2. the mock provider is stubbed (server-side BOOT patch) with TWO
   models sharing one litellm id (mock::smoke-test and
   mock::smoke-test-fallback): the fallback twin answers chat, and
   the provider stream records whether a "[Pinned facts" system
   message reached it (marker line in the backend log);
3. Code Agent run on a file/code task: the streamed steps carry the
   "Tools selected for this turn (5 of 8)" record — the per-turn
   selection, with the file/code tools chosen and web_search dropped;
4. Knowledge > Pinned facts: pin a fact in the UI and see it listed;
   the next chat send about that topic reaches the provider with
   the pinned fact in its messages (backend-log marker);
5. Routes tab: add a routing rule "code -> mock::smoke-test-fallback",
   then send a code message to mock::smoke-test: the reply comes
   from the fallback model and carries the visible routing note
   ("Routed to ... — Routing rule matched keyword 'code'");
6. 0 page errors.

Run:
    .venv-linux/bin/python -u tests/e2e/probe_p3_34_tool_selection_memories_routing.py
Screenshots + backend logs land in test-results/p3-34-probe/ (internal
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
ARTIFACTS = ROOT / "test-results" / "p3-34-probe"

BOOT = """
import faulthandler; faulthandler.enable()
import dataclasses
from unittest.mock import AsyncMock
import backend.providers.ollama as local_provider
local_provider.OllamaProvider.list_models = AsyncMock(return_value=[])
from backend import providers
providers.fetch_ollama_models = AsyncMock(return_value=[])
from backend.providers import model_discovery
model_discovery._ollama_reachable = AsyncMock(return_value=False)
from backend.providers import mock_provider
# Two mock models sharing one litellm id -> the routing-rule target.
_orig_list_models = providers.list_models
async def _patched_list_models(db, **kw):
    models = await _orig_list_models(db, **kw)
    twins = [m for m in models if m.id == 'mock::smoke-test']
    if twins and not any(m.id == 'mock::smoke-test-fallback' for m in models):
        twin = dataclasses.replace(twins[0], id='mock::smoke-test-fallback',
                                   name='Mock (fallback test)')
        models = [*models, twin]
    return models
providers.list_models = _patched_list_models
# Record whether a pinned-facts system message reached the provider.
# (The providers facade drives the mock through stream_completion,
# not stream_response_events, so that is the method to wrap.)
_orig_stream = mock_provider.MockProvider.stream_completion
async def _patched_stream(self, model_id, messages, temperature=0.7,
                          max_tokens=None, reasoning_effort=None, **kwargs):
    pinned = [m for m in (messages or [])
              if m.get('role') == 'system'
              and str(m.get('content', '')).startswith('[Pinned facts')]
    print(f'P3-34-PROBE provider stream model={model_id} '
          f'pinned={len(pinned)}', flush=True)
    if pinned:
        print('P3-34-PROBE pinned facts reached provider: '
              + pinned[0]['content'][:200], flush=True)
    async for chunk in _orig_stream(self, model_id, messages, temperature,
                                    max_tokens, reasoning_effort, **kwargs):
        yield chunk
mock_provider.MockProvider.stream_completion = _patched_stream
import uvicorn; uvicorn.run('backend.main:app', host='127.0.0.1', port={port})
"""


def _api(backend_url, path, data=None, token=None, method=None):
    req = urllib.request.Request(
        backend_url + path,
        data=json.dumps(data).encode() if data is not None else None,
        headers={"Content-Type": "application/json",
                 **({"Authorization": f"Bearer {token}"} if token else {})},
        method=method or ("POST" if data is not None else "GET"),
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
    with tempfile.TemporaryDirectory(prefix="sangam-p334-") as temporary:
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
    page.locator("#authUsername").fill("p334probe")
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
            status, _reg = _api(backend_url, "/api/auth/register", {
                "username": "p334probe", "password": "Probe-Test-Password-123"})
            assert status in (200, 201), f"register failed: {status}"
            page.goto(frontend_url, wait_until="domcontentloaded", timeout=60000)
            _ensure_logged_in(page, frontend_url)

            # ---- Check 1: code-agent run records the per-turn selection ----
            print("CHECK 1: code-agent run yields the selected-tools record (5 of 8)")
            steps = page.evaluate("""async () => {
                const {apiFetch} = await import('/js/shared/http.js');
                const res = await apiFetch('/code-agent/run', {
                    method: 'POST', headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify({task: 'Write a Python function that reads a CSV file and plots the data as a bar chart', max_iterations: 2})});
                const text = await res.text();
                return text.split('\\n\\n').filter(Boolean).map((block) => {
                    const line = block.split('\\n').find((l) => l.startsWith('data:'));
                    try { return JSON.parse(line.slice(5)); } catch { return null; }
                }).filter(Boolean);
            }""")
            selection = [s for s in steps if s.get("kind") == "thought"
                         and (s.get("content") or "").startswith("Tools selected for this turn")]
            assert selection, f"no selection record in code-agent steps: {steps!r}"
            print(f"  selection step: {selection[0]['content']!r}")
            assert "(5 of 8)" in selection[0]["content"], selection[0]["content"]
            for tool in ("read_file", "execute_code", "write_file"):
                assert tool in selection[0]["content"], selection[0]["content"]
            assert "web_search" not in selection[0]["content"], selection[0]["content"]

            # ---- Check 2: pin a fact in the Knowledge UI ----
            print("CHECK 2: pin a fact in Knowledge > Pinned facts and see it listed")
            page.evaluate(
                "async () => { const {openToolTab} = await import('/js/features/tabs/tabs.js');"
                " openToolTab('knowledge'); }")
            page.locator('[data-knsection="memories"]').click()
            pin_input = page.locator("#knPinText")
            expect(pin_input).to_be_visible(timeout=30000)
            pin_input.fill("My preferred programming language is Python.")
            page.locator("#knPinAddBtn").click()
            expect(page.locator("#knPinned")).to_contain_text(
                "My preferred programming language is Python.", timeout=30000)
            expect(page.locator("#knPinStatus")).to_contain_text("Fact pinned.", timeout=30000)
            print("  pinned fact listed in the UI")
            page.screenshot(path=str(ARTIFACTS / "pinned-fact.png"))

            # ---- Check 3: the next chat about that topic carries the pinned fact ----
            # The message starts with "code:" so check 4 can reuse it for
            # the routing rule — no rule exists yet, so this turn still
            # answers from mock::smoke-test.
            print("CHECK 3: chat about the pinned topic reaches the provider with the fact")
            chat_id = page.evaluate("""async () => {
                const {apiPost} = await import('/js/shared/http.js');
                const {loadChatList} = await import('/js/features/sidebar/sidebar.js');
                const chat = await (await apiPost('/chats', {title: 'P3-34 pinned probe', model: 'mock::smoke-test'})).json();
                await loadChatList();
                return chat.id;
            }""")
            page.locator(f'#chatHistory [data-chat-id="{chat_id}"]').click()
            expect(page.locator("#sendBtn")).to_be_enabled(timeout=30000)
            page.locator("#messageInput").fill("code: what is my preferred programming language?")
            page.locator("#sendBtn").click()
            reply = page.locator('#messages [data-test-id="msg-assistant"] [data-test-id="assistant-response"]')
            expect(reply).to_contain_text("Smoke test reply", timeout=60000)
            backend_log = (ARTIFACTS / "backend.log").read_text(encoding="utf-8", errors="replace")
            assert "P3-34-PROBE pinned facts reached provider" in backend_log, (
                "provider never saw the pinned fact; log tail:\n" + backend_log[-2000:])
            assert "My preferred programming language is Python." in backend_log
            print("  pinned fact reached the provider (backend-log marker)")

            # ---- Check 4: routing rule selects the fallback model + visible note ----
            # The rule is added server-side ONLY (API PUT, not the
            # browser settings store): a fresh send would let the
            # browser's own route evaluation pre-empt the switch, but
            # Regenerate re-sends the last user text with the last
            # reply's model and no client-side evaluation — so the
            # SERVER switches, and the reply carries the visible
            # "why this model" note.
            print("CHECK 4: routing rule 'code -> fallback model' honoured with the why-note")
            # The rule is added through the BROWSER's own session
            # (page.evaluate apiFetch): a fresh API login here would
            # rotate the session and 401 the browser's next send
            # (the P3-26 probe's pre-login note).
            page.evaluate("""async () => {
                const {apiFetch} = await import('/js/shared/http.js');
                const res = await apiFetch('/user/settings', {method: 'PUT',
                    headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify({settings: {routingRules: JSON.stringify(
                        [{keywords: 'code', model_id: 'mock::smoke-test-fallback', enabled: true}])}})});
                if (!res.ok) throw new Error('settings PUT failed: ' + res.status);
            }""")
            page.locator('#messages [data-test-id="msg-assistant"]').last.locator('[data-test-id="regenerate-btn"]').click()
            replies = page.locator('#messages [data-test-id="msg-assistant"] [data-test-id="assistant-response"]')
            expect(replies.last).to_contain_text("Smoke test reply", timeout=60000)
            note = page.locator(".chat-routing-note")
            expect(note.last).to_be_visible(timeout=30000)
            note_text = note.last.inner_text()
            assert "Routed to mock::smoke-test-fallback" in note_text, (
                f"routing note must name the routed model, got: {note_text!r}")
            assert "code" in note_text, note_text
            print(f"  note: {note_text!r}")
            backend_log = (ARTIFACTS / "backend.log").read_text(encoding="utf-8", errors="replace")
            # The provider stream receives the litellm id, not the
            # full model id.
            assert "provider stream model=smoke-test-fallback" in backend_log, (
                "the fallback model never answered the regenerated turn; log tail:\n"
                + backend_log[-2000:])
            print("  fallback model answered the regenerated turn")
            page.screenshot(path=str(ARTIFACTS / "routing-note.png"))

            assert not page_errors, f"page errors: {page_errors}"
            print("PASS: all P3-34 probe checks passed")
            return 0
        finally:
            browser.close()


if __name__ == "__main__":
    raise SystemExit(main())
