"""Standalone browser probe for batch P3-35 (blind compare + cookbook).

Drives the P3-35 surfaces end to end in the REAL browser against a fresh
scratch DB with the mock provider (no live keys, no user data):

1. isolated source snapshot + fresh sqlite DB + mock provider, with a
   second mock model patched into the catalog (the mock ships one model;
   the blind run needs 2 — same twin trick as probe_p3_26);
2. open Work -> Agents -> Compare, tick Blind, run one prompt: the two
   cards read "Model A" / "Model B", no model name is visible in the
   results grid, and NO data-model attribute exists anywhere in the
   grid (the old client-side blind mode leaked the real id there);
3. synthesise while still blind: the synthesis block contains no model
   name either;
4. pick winner A: the vote saves, the reveal names both models in the
   status line, the card headers now show the real model names, and
   the "Your blind picks prefer …" line appears;
5. open Settings -> Models -> Cookbook: a recommended model shows
   with fit status and a Download button; clicking Download with
   Ollama unreachable reports the failure honestly (no fake success).

Run:
    .venv-linux/bin/python -u tests/e2e/probe_p3_35_blind_compare_cookbook.py
Screenshots + backend logs land in test-results/p3-35-probe/ (internal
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
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from cryptography.fernet import Fernet
from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
ARTIFACTS = ROOT / "test-results" / "p3-35-probe"

BOOT = """
import faulthandler; faulthandler.enable()
from unittest.mock import AsyncMock
import backend.providers.ollama as local_provider
local_provider.OllamaProvider.list_models = AsyncMock(return_value=[])
from backend import providers
providers.fetch_ollama_models = AsyncMock(return_value=[])
from backend.providers import model_discovery
model_discovery._ollama_reachable = AsyncMock(return_value=False)
import dataclasses
_orig_list_models = providers.list_models
async def _patched_list_models(db, **kw):
    models = await _orig_list_models(db, **kw)
    twins = [m for m in models if m.id == 'mock::smoke-test']
    if twins and not any(m.id == 'mock::smoke-test-second' for m in models):
        twin = dataclasses.replace(twins[0], id='mock::smoke-test-second',
                                   name='Mock (second test model)')
        models = [*models, twin]
    return models
providers.list_models = _patched_list_models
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


def main() -> int:
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="sangam-p335-") as temporary:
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
            DATABASE_URL=f"sqlite+aiosqlite:///{(snapshot / 'probe.db').as_posix()}",
            ALLOWED_ORIGINS=json.dumps([frontend_url, frontend_alias]),
            FEATURE_MCP="false", FEATURE_LEARNING="true",
            OLLAMA_AUTO_START="false",
            VOICE_TTS_ENGINE="none", VOICE_STT_ENGINE="none",
            IMAGE_GEN_ENGINE="none",
            WORKSPACE_ROOT=str(code_workspace))
        backend = Backend(snapshot, port, env, backend_cwd)
        try:
            backend.start("backend.log")
            return _probe(frontend_url, backend_url, backend)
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
    page.locator("#authUsername").fill("p335probe")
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


def _open_compare(page):
    _open_tab(page, "work.agents", "[data-agentsub='compare']")
    page.locator("[data-agentsub='compare']").click()
    expect(page.locator("#cmpPrompt")).to_be_visible(timeout=15000)


def _open_settings_models(page):
    page.locator("#tabAdd").click()
    page.locator('[data-tab-page="settings"]').click()
    page.wait_for_timeout(2000)
    page.locator('[data-cat="models"]').click()
    page.wait_for_timeout(2000)
    expect(page.locator(".fit-section")).to_be_visible(timeout=20000)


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
                "username": "p335probe", "password": "Probe-Test-Password-123"})
            assert status in (200, 201), f"register failed: {status}"
            page.goto(frontend_url, wait_until="domcontentloaded", timeout=60000)
            _ensure_logged_in(page, frontend_url)

            # ============ Check 1: blind run hides identities ============
            print("CHECK 1: blind compare — letters only, no identity in the grid or DOM")
            _open_compare(page)
            expect(page.locator("#cmpRun")).to_be_enabled(timeout=30000)
            page.locator("#cmpPrompt").fill("Explain photosynthesis in one sentence.")
            page.locator("#cmpBlind").check()
            page.locator("#cmpRun").click()
            results = page.locator("#cmpResults")
            expect(results.locator(".cmp-card")).to_have_count(2, timeout=60000)
            expect(page.locator("#cmpStatus")).to_contain_text(
                "Both replies are in", timeout=60000)
            expect(results).to_contain_text("Model A", timeout=30000)
            expect(results).to_contain_text("Model B", timeout=30000)
            grid_text = results.inner_text()
            assert "Mock" not in grid_text and "mock::" not in grid_text, (
                f"model identity visible in blind grid: {grid_text!r}")
            leaked = page.evaluate(
                "() => document.querySelectorAll('#cmpResults [data-model]').length")
            assert leaked == 0, f"{leaked} data-model attribute(s) in the blind grid"
            leaked_html = page.evaluate(
                "() => document.querySelector('#cmpResults').innerHTML")
            assert "mock::smoke-test" not in leaked_html, "model id in blind grid HTML"
            page.screenshot(path=str(ARTIFACTS / "blind-run.png"))
            print("PASS check 1: Model A/B only, no data-model in the DOM")

            # ============ Check 2: blind synthesis hides identities =====
            print("CHECK 2: synthesise while blind — no model name in the synthesis")
            expect(page.locator("#cmpSynth")).to_be_enabled(timeout=30000)
            page.locator("#cmpSynth").click()
            synth = page.locator("#cmpSynthOut")
            expect(synth).to_contain_text("Based on:", timeout=30000)
            synth_text = synth.inner_text()
            assert synth_text.strip(), "empty synthesis"
            assert "Mock" not in synth_text, f"identity in blind synthesis: {synth_text!r}"
            assert "mock::" not in synth_text, f"identity in blind synthesis: {synth_text!r}"
            expect(synth).to_contain_text("Based on: Model A", timeout=30000)
            print(f"  synthesis: {synth_text[:120]!r}")
            print("PASS check 2: blind synthesis names no model")

            # ============ Check 3: pick a winner, see the reveal ========
            print("CHECK 3: pick winner A — vote saves, identities revealed")
            page.locator("#cmpResults [data-letter='A'] [data-winner]").click()
            expect(page.locator("#cmpStatus")).to_contain_text(
                "Identities revealed", timeout=30000)
            status_text = page.locator("#cmpStatus").inner_text()
            assert "Model A = " in status_text and "Model B = " in status_text, (
                f"reveal missing from status: {status_text!r}")
            headers = results.locator(".cmp-card-head strong").all_inner_texts()
            assert any("Mock" in h for h in headers), f"headers not revealed: {headers}"
            expect(page.locator("[data-cmp-blind-prefs]")).to_contain_text(
                "Your blind picks prefer", timeout=30000)
            print(f"  {status_text!r}")
            page.screenshot(path=str(ARTIFACTS / "blind-reveal.png"))
            print("PASS check 3: reveal + blind preference line shown")

            # ============ Check 4: cookbook + honest download ============
            print("CHECK 4: cookbook — recommended model with fit status, honest download failure")
            _open_settings_models(page)
            cookbook = page.locator("[data-fit-cookbook-out]")
            expect(cookbook.locator(".fit-row").first).to_be_visible(timeout=30000)
            rows = cookbook.locator(".fit-row")
            assert rows.count() > 0
            first = rows.first.inner_text()
            assert "fits on this machine" in first or "does not fit on this machine" in first, (
                f"first cookbook row has no fit status: {first!r}")
            dl = rows.first.locator("[data-cookbook-download]")
            expect(dl).to_be_visible(timeout=15000)
            model = dl.get_attribute("data-cookbook-download")
            print(f"  first cookbook row: {first.splitlines()[0]!r} (download {model})")
            dl.click()
            row_status = rows.first.locator("[data-cookbook-status]")
            expect(row_status).to_contain_text("Could not download", timeout=30000)
            status = row_status.inner_text()
            assert "not reachable" in status, f"honest Ollama error missing: {status!r}"
            assert "downloaded." not in status, f"fake success in cookbook status: {status!r}"
            page.screenshot(path=str(ARTIFACTS / "cookbook.png"))
            print(f"  {status!r}")
            print("PASS check 4: cookbook row + honest unreachable download")

            assert not page_errors, f"page errors: {page_errors}"
            print("PASS: all P3-35 probe checks passed (0 page errors)")
            return 0
        finally:
            browser.close()


if __name__ == "__main__":
    raise SystemExit(main())
