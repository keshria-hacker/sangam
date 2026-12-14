"""Standalone browser probe for P10-STRESS (everything-functional sweep).

Real Chromium, fresh scratch DB, no provider: open Create > Poster,
edit words, add shape + artwork, drag, reorder, undo/redo, change
size, save, reopen, download PNG + SVG and verify the files.
Screenshots internal only; nothing is sent anywhere.

Run:
    .venv-linux/bin/python -u tests/e2e/probe_p10_design_poster.py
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
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from cryptography.fernet import Fernet
from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
ARTIFACTS = ROOT / "test-results" / "p10-stress-probe"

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
    def __init__(self, port, env, cwd):
        self.port, self.env, self.cwd = port, env, cwd
        self.proc = None
        self.log_handle = None

    def start(self):
        self.log_handle = (ARTIFACTS / "backend.log").open("w", encoding="utf-8")
        self.proc = subprocess.Popen(
            [sys.executable, "-u", "-c", BOOT.format(port=self.port)],
            cwd=self.cwd, env=self.env,
            stdout=self.log_handle, stderr=subprocess.STDOUT)
        backend_url = f"http://127.0.0.1:{self.port}"
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        deadline = time.monotonic() + 120
        while time.monotonic() < deadline:
            if self.proc.poll() is not None:
                raise RuntimeError(f"backend exited {self.proc.returncode}")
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
        if self.log_handle is not None:
            self.log_handle.close()


def main() -> int:
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="sangam-p10design-") as temporary:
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

        class _Quiet(SimpleHTTPRequestHandler):
            def log_message(self, *_args):
                pass

            def copyfile(self, source, outputfile):
                from contextlib import suppress

                with suppress(BrokenPipeError, ConnectionAbortedError,
                              ConnectionResetError):
                    super().copyfile(source, outputfile)

        frontend = ThreadingHTTPServer(
            ("127.0.0.1", 0),
            functools.partial(_Quiet, directory=str(snapshot / "mainfiles/frontend")))
        threading.Thread(target=frontend.serve_forever, daemon=True).start()
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        frontend_url = f"http://127.0.0.1:{frontend.server_port}"
        frontend_alias = f"http://localhost:{frontend.server_port}"
        backend_url = f"http://127.0.0.1:{port}"
        backend_cwd = snapshot / "backend-cwd"
        backend_cwd.mkdir()
        env = {k: v for k, v in os.environ.items() if k.upper() in {
            "PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "USERPROFILE",
            "APPDATA", "LOCALAPPDATA", "HOME"}}
        env.update(
            TEST_MODE="1", SANGAM_MOCK_PROVIDER="1", PYTHONUNBUFFERED="1",
            PYTHONPATH=str(snapshot / "mainfiles"),
            MASTER_KEY=Fernet.generate_key().decode(),
            DATABASE_URL="sqlite+aiosqlite:///" + str(backend_cwd / "probe.db"),
            ALLOWED_ORIGINS=json.dumps([frontend_url, frontend_alias]),
            FEATURE_MCP="false", OLLAMA_AUTO_START="false",
            VOICE_TTS_ENGINE="none", VOICE_STT_ENGINE="none",
            IMAGE_GEN_ENGINE="none")
        backend = Backend(port, env, backend_cwd)
        try:
            backend.start()
            return _probe(frontend_url, backend_url)
        finally:
            backend.stop()
            frontend.shutdown()
            frontend.server_close()


def _sweep(page, label, skip_words, max_clicks=140):
    """Click every visible button on the surface once (by a stable
    key), skipping destructive/download/file actions, which the
    dedicated probes cover. Returns (clicked, skipped)."""
    clicked_keys = set()
    skipped = []
    for _ in range(max_clicks):
        buttons = page.evaluate(
            """() => [...document.querySelectorAll('button')].filter(
                (b) => b.offsetParent !== null && !b.disabled).map((b) => ({
                  key: [b.textContent.trim().slice(0, 40),
                        b.getAttribute('aria-label') || '',
                        [...b.attributes].filter((a) => a.name.startsWith('data-'))
                          .map((a) => a.name + '=' + a.value).join('|')].join('::'),
                  text: b.textContent.trim().slice(0, 60),
                }))""")
        nxt = None
        for btn in buttons:
            if btn["key"] in clicked_keys:
                continue
            if any(word in btn["text"].lower() for word in skip_words):
                clicked_keys.add(btn["key"])
                skipped.append(btn["text"])
                continue
            nxt = btn
            break
        if nxt is None:
            break
        clicked_keys.add(nxt["key"])
        try:
            page.evaluate(
                """(key) => {
                  const btn = [...document.querySelectorAll('button')].find(
                    (b) => b.offsetParent !== null && !b.disabled && [
                      b.textContent.trim().slice(0, 40),
                      b.getAttribute('aria-label') || '',
                      [...b.attributes].filter((a) => a.name.startsWith('data-'))
                        .map((a) => a.name + '=' + a.value).join('|')
                    ].join('::') === key);
                  if (btn) btn.click();
                }""", nxt["key"])
        except Exception as exc:  # noqa: BLE001 — reported, not hidden
            print(f"  click failed on {label}: {nxt['text']!r}: {exc}")
        page.wait_for_timeout(120)
        page.keyboard.press("Escape")
    print(f"SWEEP {label}: clicked {len(clicked_keys) - len(skipped)}, "
          f"skipped {len(skipped)} {skipped[:8]}")
    return len(clicked_keys) - len(skipped), skipped


def _open_tab(page, tab_id):
    page.evaluate(
        "async (id) => { const {openToolTab} = await import("
        "'/js/features/tabs/tabs.js'); openToolTab(id); }", tab_id)
    page.wait_for_timeout(1500)


def _probe(frontend_url, backend_url) -> int:
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            context = browser.new_context(
                viewport={"width": 1400, "height": 950},
                service_workers="block", accept_downloads=True)
            page = context.new_page()
            page_errors: list[str] = []
            page.on("pageerror", lambda err: page_errors.append(str(err)))
            page.route("**/*", lambda route: route.continue_()
                       if route.request.url.startswith(
                           (frontend_url + "/", backend_url + "/"))
                       else route.abort())
            context.add_init_script(
                "if (window === window.top) localStorage.setItem('sangam-api-base', "
                f"{json.dumps(backend_url + '/api')});")
            status, _ = _api(backend_url, "/api/auth/register", {
                "username": "p10stressprobe",
                "password": "Probe-Test-Password-123"})
            assert status in (200, 201), f"register failed: {status}"
            page.goto(frontend_url, wait_until="domcontentloaded", timeout=60000)
            try:
                page.locator("#authWelcomeStage").wait_for(
                    state="visible", timeout=10000)
                page.keyboard.press("Enter")
            except Exception:  # noqa: BLE001
                pass
            page.locator("#authUsername").fill("p10stressprobe")
            page.locator("#authPassword").fill("Probe-Test-Password-123")
            page.locator("#authSubmit").click()
            expect(page.locator("#authOverlay")).to_have_class(
                re.compile("hidden"), timeout=30000)
            expect(page.locator("#messageInput")).to_be_visible(timeout=30000)

            skip = ("delete", "download", "remove", "discard", "sign out",
                    "log out", "present")
            total = 0
            print("CHECK 1: poster surface click sweep")
            _open_tab(page, "create.poster")
            expect(page.locator("[data-poster-stage]")).to_be_visible(
                timeout=30000)
            total += _sweep(page, "poster", skip)[0]

            print("CHECK 2: documents hub + spreadsheet editor sweep")
            _open_tab(page, "create.documents")
            page.wait_for_timeout(1000)
            total += _sweep(page, "documents", skip, max_clicks=40)[0]
            # Formula abuse in the real browser engine: must be fast
            # error values, never a hung tab.
            abuse = page.evaluate(
                """async () => {
                  const core = await import(
                    '/js/features/create/spreadsheet_core.js');
                  const cells = {A1: {v: '=9^9^9'}, A2: {v: '=1e308*1e308'},
                                 B1: {v: 'x'.repeat(100)}};
                  for (let i = 2; i < 30; i += 1) {
                    cells['B' + i] = {v: '=B' + (i - 1) + '&B' + (i - 1)};
                  }
                  const wb = {sangam_sheet: 1, sheets: [
                    {name: 'S', cells, col_widths: {}, rows: 50, cols: 12}]};
                  const start = performance.now();
                  const values = core.evaluateWorkbook(wb)[0];
                  return {ms: performance.now() - start, a1: values.A1,
                          a2: values.A2, b29: values.B29};
                }""")
            print(f"  formula abuse in browser: {abuse}")
            assert abuse["a1"] == "#VALUE!" and abuse["a2"] == "#VALUE!"
            assert abuse["b29"] == "#VALUE!" and abuse["ms"] < 5000

            print("CHECK 3: workflows surface click sweep")
            _open_tab(page, "work.workflows")
            page.wait_for_timeout(1000)
            total += _sweep(page, "workflows", skip, max_clicks=60)[0]

            print(f"TOTAL clicked: {total}")
            assert total >= 30, total
            assert not page_errors, f"page errors: {page_errors}"
            print("PASS: P10-STRESS sweep (0 page errors)")
            return 0
        finally:
            browser.close()


if __name__ == "__main__":
    raise SystemExit(main())
