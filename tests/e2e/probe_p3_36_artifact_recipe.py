"""Standalone browser probe for batch P3-36 (artifact recipe + re-run / vary).

Drives the P3-36 layer end to end in the REAL browser against a
fresh scratch DB with the mock provider (no live keys, no user data,
no live network):

1. isolated source snapshot + fresh sqlite DB + mock provider;
2. the image engine is stubbed server-side (BOOT patch): a fake
   engine returning a real 1x1 PNG, so generation runs without a
   live engine or key;
3. Image tab: generate "a red barn at dusk", open the gallery item
   and see the recipe (prompt + model + "unknown" seed — the Image
   tab form sends no seed);
4. Re-run: a NEW gallery item appears whose recipe holds the same
   prompt and a "Derived from" link to the original;
5. Vary: edit the prompt to "a blue barn at dusk" and see a NEW
   gallery item whose recipe holds the EDITED prompt;
6. 0 page errors.

Run:
    .venv-linux/bin/python -u tests/e2e/probe_p3_36_artifact_recipe.py
Screenshots + backend logs land in test-results/p3-36-probe/ (internal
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
ARTIFACTS = ROOT / "test-results" / "p3-36-probe"

BOOT = """
import faulthandler; faulthandler.enable()
from unittest.mock import AsyncMock
import backend.providers.ollama as local_provider
local_provider.OllamaProvider.list_models = AsyncMock(return_value=[])
from backend import providers
providers.fetch_ollama_models = AsyncMock(return_value=[])
from backend.providers import model_discovery
model_discovery._ollama_reachable = AsyncMock(return_value=False)
import base64 as _b64
import backend.image_gen.service as _svc
from backend.image_gen.engines import GeneratedImage
_PNG = _b64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==")
class _FakeEngine:
    name = "probe-fake"
    def is_available(self):
        return True
    def generate(self, prompt, _neg="", _size="1024x1024", n=1, **kw):
        print(f"P3-36-PROBE engine generate prompt={prompt!r}", flush=True)
        return [GeneratedImage(_PNG, "image/png") for _ in range(n)]
_svc.resolve_image_engine = lambda _cfg: _FakeEngine()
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
    with tempfile.TemporaryDirectory(prefix="sangam-p336-") as temporary:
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
    page.locator("#authUsername").fill("p336probe")
    page.locator("#authPassword").fill("Probe-Test-Password-123")
    page.locator("#authSubmit").click()
    expect(page.locator("#authOverlay")).to_have_class(
        re.compile("hidden"), timeout=30000)
    expect(page.locator("#messageInput")).to_be_visible(timeout=30000)


def _gallery_ids(page):
    return page.evaluate(
        "JSON.parse(localStorage.getItem('sangam-image-gallery') || '[]')"
        ".map((item) => item.id)")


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
                "username": "p336probe", "password": "Probe-Test-Password-123"})
            assert status in (200, 201), f"register failed: {status}"
            page.goto(frontend_url, wait_until="domcontentloaded", timeout=60000)
            _ensure_logged_in(page, frontend_url)

            # ---- Check 1: generate in the Image tab, open it, see the recipe ----
            print("CHECK 1: generate an image and see its recipe in the detail panel")
            page.evaluate(
                "async () => { const {openToolTab} = await import('/js/features/tabs/tabs.js');"
                " openToolTab('images'); }")
            prompt = page.locator("#studioPrompt")
            expect(prompt).to_be_visible(timeout=30000)
            prompt.fill("a red barn at dusk")
            generate = page.locator("#studioGenerate")
            expect(generate).to_be_enabled(timeout=30000)
            generate.click()
            expect(page.locator("#imageGallery .gallery-item")).to_have_count(1, timeout=60000)
            first_id = _gallery_ids(page)[0]
            print(f"  generated media id: {first_id}")
            page.locator("#imageGallery .gallery-item img").first.click()
            detail = page.locator("#imageDetail")
            expect(detail).to_be_visible(timeout=30000)
            expect(detail.locator(".recipe-prompt")).to_contain_text(
                "a red barn at dusk", timeout=30000)
            expect(detail.locator(".recipe-model")).to_contain_text("probe-fake")
            # The Image tab form sends no seed: the recipe records it unknown.
            expect(detail.locator(".recipe-seed")).to_contain_text("unknown")
            print("  recipe shows prompt + probe-fake model + unknown seed")
            page.screenshot(path=str(ARTIFACTS / "recipe-detail.png"))

            # ---- Check 2: Re-run produces a new artifact linked to the original ----
            print("CHECK 2: Re-run produces a new artifact with the same recipe")
            detail.locator('[data-act="rerun"]').click()
            expect(page.locator("#imageGallery .gallery-item")).to_have_count(2, timeout=60000)
            expect(detail.locator(".recipe-source")).to_contain_text(first_id, timeout=30000)
            expect(detail.locator(".recipe-prompt")).to_contain_text("a red barn at dusk")
            rerun_id = _gallery_ids(page)[0]
            assert rerun_id != first_id, "re-run must produce a NEW artifact id"
            print(f"  re-run media id: {rerun_id} (derived from {first_id})")
            page.screenshot(path=str(ARTIFACTS / "rerun-detail.png"))

            # ---- Check 3: Vary with an edited prompt ----
            print("CHECK 3: Vary with an edited prompt produces a new artifact")
            detail.locator("#varyPrompt").fill("a blue barn at dusk")
            detail.locator('[data-act="vary-run"]').click()
            expect(page.locator("#imageGallery .gallery-item")).to_have_count(3, timeout=60000)
            expect(detail.locator(".recipe-prompt")).to_contain_text(
                "a blue barn at dusk", timeout=30000)
            expect(detail.locator(".recipe-source")).to_contain_text(rerun_id, timeout=30000)
            vary_id = _gallery_ids(page)[0]
            assert vary_id not in (first_id, rerun_id), "vary must produce a NEW artifact id"
            print(f"  vary media id: {vary_id} (derived from {rerun_id})")
            page.screenshot(path=str(ARTIFACTS / "vary-detail.png"))

            assert not page_errors, f"page errors: {page_errors}"
            print("PASS: all P3-36 probe checks passed")
            return 0
        finally:
            browser.close()


if __name__ == "__main__":
    raise SystemExit(main())
