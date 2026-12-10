"""Standalone browser probe for batch P3-26 (quota-aware provider routing).

Drives the P3-26 resilience layer end to end in the REAL browser
against a fresh scratch DB with the mock provider (no live keys, no
user data, no live network):

1. isolated source snapshot + fresh sqlite DB + mock provider;
2. the mock provider is stubbed (server-side BOOT patch) with TWO
   models sharing one litellm id (mock::smoke-test and
   mock::smoke-test-fallback): the first answers every call with a
   real HTTP 429 (Retry-After 30), the second answers with usage the
   stub itself reports (42 in / 17 out);
3. a real chat send with mock::smoke-test falls back to the fallback
   model: the reply text arrives, and the reply carries the visible
   fallback note ("Switched to … — … hit its rate limit");
4. GET /api/routing/health shows the cooled-down provider, and POST
   /api/routing/fallback-chain previews the chain;
5. Settings > Usage renders the ledger: one row for provider mock /
   model mock::smoke-test-fallback with 42 input / 17 output tokens,
   and the fallback counted;
6. 0 page errors.

Run:
    .venv-linux/bin/python -u tests/e2e/probe_p3_26_quota_routing.py
Screenshots + backend logs land in test-results/p3-26-probe/ (internal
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
ARTIFACTS = ROOT / "test-results" / "p3-26-probe"

BOOT = """
import faulthandler; faulthandler.enable()
import dataclasses
import httpx
from unittest.mock import AsyncMock
import backend.providers.ollama as local_provider
local_provider.OllamaProvider.list_models = AsyncMock(return_value=[])
from backend import providers
providers.fetch_ollama_models = AsyncMock(return_value=[])
from backend.providers import model_discovery
model_discovery._ollama_reachable = AsyncMock(return_value=False)
from backend.providers import mock_provider
from backend.providers.base import ProviderStreamChunk
from backend.response_events import FinishReason, UsageInfo
# Two mock models sharing one litellm id -> the implicit fallback chain.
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
# The first model answers every call with a real 429 (Retry-After 30);
# the fallback model answers, reporting usage the stub itself declares.
_orig_stream = mock_provider.MockProvider.stream_completion
async def _patched_stream(self, model_id, messages, temperature=0.7,
                          max_tokens=None, reasoning_effort=None, **kwargs):
    if model_id == 'smoke-test':
        request = httpx.Request('POST', 'https://provider.invalid/v1/chat')
        response = httpx.Response(429, headers={'retry-after': '30'}, request=request,
            json={'error': {'message': 'Rate limit exceeded', 'code': 'rate_limit', 'type': 'rate_limit'}})
        raise httpx.HTTPStatusError('429 error', request=request, response=response)
    async for chunk in _orig_stream(self, model_id, messages, temperature,
                                    max_tokens, reasoning_effort, **kwargs):
        if chunk.finish_reason is not None:
            yield ProviderStreamChunk(text='', finish_reason=chunk.finish_reason,
                usage=UsageInfo(input_tokens=42, output_tokens=17, total_tokens=59))
        else:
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
    with tempfile.TemporaryDirectory(prefix="sangam-p326-") as temporary:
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
    page.locator("#authUsername").fill("p326probe")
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
            status, reg = _api(backend_url, "/api/auth/register", {
                "username": "p326probe", "password": "Probe-Test-Password-123"})
            assert status in (200, 201), f"register failed: {status}"
            token = reg.get("access_token")
            # Opt in BEFORE the browser login (the setup token may 401
            # after login — session rotation; see the P3-24 probe note).
            status, _ = _api(backend_url, "/api/user/settings",
                             {"settings": {"analyticsOptIn": True}}, token=token,
                             method="PUT")
            assert status == 200, f"settings opt-in failed: {status}"
            page.goto(frontend_url, wait_until="domcontentloaded", timeout=60000)
            _ensure_logged_in(page, frontend_url)

            # ---- Check 1: fallback chain preview + health (page API path) ----
            print("CHECK 1: fallback-chain preview lists the twin; health cools the 429 provider")
            preview = page.evaluate("""async () => {
                const {apiFetch} = await import('/js/shared/http.js');
                const res = await apiFetch('/routing/fallback-chain', {
                    method: 'POST', headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify({model_id: 'mock::smoke-test'})});
                return res.json();
            }""")
            assert preview["chain"] == ["mock::smoke-test-fallback"], (
                f"preview chain must be the twin, got: {preview!r}")
            print(f"  preview chain: {preview['chain']!r}")

            # ---- Check 2: real chat send falls back, note visible ----
            print("CHECK 2: chat with mock::smoke-test answers via fallback + visible note")
            chat_id = page.evaluate("""async () => {
                const {apiPost} = await import('/js/shared/http.js');
                const {loadChatList} = await import('/js/features/sidebar/sidebar.js');
                const chat = await (await apiPost('/chats', {title: 'P3-26 fallback probe', model: 'mock::smoke-test'})).json();
                await loadChatList();
                return chat.id;
            }""")
            page.locator(f'#chatHistory [data-chat-id="{chat_id}"]').click()
            expect(page.locator("#sendBtn")).to_be_enabled(timeout=30000)
            expect(page.locator("#modelSelectorBtn")).to_contain_text("Mock (smoke test)", timeout=30000)
            expect(page.locator("#tokenCounter")).not_to_be_empty(timeout=30000)
            page.locator("#messageInput").fill("Fallback probe: what is two plus two?")
            page.locator("#sendBtn").click()
            reply = page.locator('#messages [data-test-id="msg-assistant"] [data-test-id="assistant-response"]')
            expect(reply).to_contain_text("Smoke test reply", timeout=60000)
            note = page.locator(".chat-provider-fallback")
            expect(note).to_be_visible(timeout=30000)
            note_text = note.inner_text()
            assert "Switched to" in note_text and "rate limit" in note_text, (
                f"fallback note must name the switch + reason, got: {note_text!r}")
            print(f"  note: {note_text!r}")
            page.screenshot(path=str(ARTIFACTS / "fallback-note.png"))

            # ---- Check 3: health shows the cooled-down provider ----
            print("CHECK 3: /routing/health reports mock cooled down after its 429")
            health = page.evaluate("""async () => {
                const {apiFetch} = await import('/js/shared/http.js');
                return (await apiFetch('/routing/health')).json();
            }""")
            assert "mock" in health["cooled_down_providers"], (
                f"mock must be cooled down, got: {health['cooled_down_providers']!r}")
            assert "mock" not in health["usable_providers"], (
                f"mock must not be usable while cooled, got: {health['usable_providers']!r}")
            print(f"  cooled down: {health['cooled_down_providers']!r}")

            # ---- Check 4: Usage ledger renders real rows ----
            print("CHECK 4: Settings > Usage shows the ledger row + fallback count")
            stats = page.evaluate("""async () => {
                const {apiFetch} = await import('/js/shared/http.js');
                return (await apiFetch('/analytics/stats?days=14')).json();
            }""")
            rows = stats.get("by_provider_model") or []
            assert len(rows) == 1, f"one ledger row expected, got: {rows!r}"
            assert rows[0]["provider"] == "mock", rows
            assert rows[0]["model"] == "mock::smoke-test-fallback", rows
            assert rows[0]["input_tokens"] == 42, rows
            assert rows[0]["output_tokens"] == 17, rows
            assert stats["fallbacks"]["count"] == 1, stats["fallbacks"]
            page.locator("#tabAdd").click()
            page.locator('[data-tab-page="settings"]').click()
            page.wait_for_timeout(2000)
            page.locator('[data-cat="usage"]').click()
            page.wait_for_timeout(2000)
            usage = page.locator(".analytics-tab")
            expect(usage).to_contain_text("mock::smoke-test-fallback", timeout=20000)
            expect(usage).to_contain_text("42", timeout=20000)
            expect(usage).to_contain_text("1 request switched to a fallback provider", timeout=20000)
            print(f"  ledger row: {rows[0]!r}")
            page.screenshot(path=str(ARTIFACTS / "usage-ledger.png"))

            assert not page_errors, f"page errors: {page_errors}"
            print("PASS: all P3-26 probe checks passed")
            return 0
        finally:
            browser.close()


if __name__ == "__main__":
    raise SystemExit(main())
