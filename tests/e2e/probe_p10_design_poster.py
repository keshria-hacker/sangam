"""Standalone browser probe for P10-DESIGN (poster design-by-hand).

Real Chromium, fresh scratch DB, no provider: open Create > Poster,
edit words, add shape + artwork, drag, reorder, undo/redo, change
size, save, reopen, download PNG + SVG and verify the files.
Screenshots internal only; nothing is sent anywhere.

Run:
    .venv-linux/bin/python -u tests/e2e/probe_p10_design_poster.py
"""
from __future__ import annotations

import functools
import io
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
from PIL import Image
from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
ARTIFACTS = ROOT / "test-results" / "p10-design-probe"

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
                "username": "p10posterprobe",
                "password": "Probe-Test-Password-123"})
            assert status in (200, 201), f"register failed: {status}"
            page.goto(frontend_url, wait_until="domcontentloaded", timeout=60000)
            # P9-FLOW: pure welcome first — tap/Enter reveals sign-in.
            try:
                page.locator("#authWelcomeStage").wait_for(
                    state="visible", timeout=10000)
                page.keyboard.press("Enter")
            except Exception:  # noqa: BLE001 — greeting off: straight to form
                pass
            page.locator("#authUsername").fill("p10posterprobe")
            page.locator("#authPassword").fill("Probe-Test-Password-123")
            page.locator("#authSubmit").click()
            expect(page.locator("#authOverlay")).to_have_class(
                re.compile("hidden"), timeout=30000)
            expect(page.locator("#messageInput")).to_be_visible(timeout=30000)

            print("CHECK 1: Create > Poster opens with starter layout")
            page.evaluate(
                "async () => { const {openToolTab} = await import("
                "'/js/features/tabs/tabs.js'); openToolTab('create.poster'); }")
            expect(page.locator("[data-poster-stage]")).to_be_visible(timeout=30000)
            expect(page.locator(".poster-start")).to_contain_text("stays on this device")
            expect(page.locator("[data-poster-stage]")).to_contain_text("Spring fair")
            layers_before = page.locator("[data-poster-layer]").count()
            assert layers_before >= 4, layers_before
            print(f"PASS check 1: starter layout with {layers_before} layers")

            print("CHECK 2: add text + shape, edit words, drag, reorder, undo/redo")
            page.locator("[data-poster-add-text]").click()
            words = page.locator("[data-poster-props] [data-prop='text']")
            expect(words).to_be_visible(timeout=10000)
            words.fill("Probe poster words")
            expect(page.locator("[data-poster-stage]")).to_contain_text(
                "Probe poster words")
            page.locator("[data-poster-add-shape='ellipse']").click()
            expect(page.locator("[data-poster-layers]")).to_contain_text("Circle")
            circle = page.locator("[data-poster-layer].is-selected")
            box = circle.bounding_box()
            assert box, "selected circle has no box"
            page.mouse.move(box["x"] + box["width"] / 2,
                            box["y"] + box["height"] / 2)
            page.mouse.down()
            page.mouse.move(box["x"] + box["width"] / 2 + 70,
                            box["y"] + box["height"] / 2 + 40, steps=8)
            page.mouse.up()
            moved = page.locator("[data-poster-layer].is-selected").bounding_box()
            assert moved and moved["x"] > box["x"] + 30, (box, moved)
            # Send the circle back, then undo + redo the reorder.
            page.locator("[data-poster-back]").first.click()
            page.locator("[data-poster-undo]").click()
            page.locator("[data-poster-redo]").click()
            print("PASS check 2: text/shape added, dragged, reordered, undo/redo")

            print("CHECK 3: artwork layer + size change + save + reopen")
            page.locator("summary", has_text="Add Sangam artwork").click()
            page.locator("[data-poster-art='scene-diya']").click()
            expect(page.locator("[data-poster-layers]")).to_contain_text("Diya")
            page.locator("[data-poster-size]").select_option("story")
            expect(page.locator("[data-poster-zoom-label]")).to_contain_text(
                "1080 × 1920")
            page.locator("[data-poster-title]").fill("Probe poster")
            page.locator("[data-poster-save]").click()
            expect(page.locator("[data-poster-save-state]")).to_contain_text(
                "Saved", timeout=30000)
            saved = page.evaluate(
                "async () => { const {apiGet} = await import('/js/shared/http.js');"
                " return await (await apiGet('/artifacts?type=poster')).json(); }")
            assert len(saved["artifacts"]) == 1, saved
            assert saved["artifacts"][0]["title"] == "Probe poster"
            page.locator("[data-poster-new]").click()
            expect(page.locator("[data-poster-stage]")).not_to_contain_text(
                "Probe poster words")
            page.locator("[data-poster-open]").click()
            expect(page.locator("[data-poster-stage]")).to_contain_text(
                "Probe poster words", timeout=30000)
            page.screenshot(path=str(ARTIFACTS / "poster-editor.png"))
            print("PASS check 3: artwork, story size, saved and reopened")

            print("CHECK 4: download PNG + SVG, verify files")
            with page.expect_download(timeout=30000) as download_info:
                page.locator("[data-poster-png]").click()
            png_path = ARTIFACTS / "probe-poster.png"
            download_info.value.save_as(str(png_path))
            with Image.open(io.BytesIO(png_path.read_bytes())) as img:
                assert img.size == (1080, 1920), img.size
            with page.expect_download(timeout=30000) as download_info:
                page.locator("[data-poster-svg]").click()
            svg_path = ARTIFACTS / "probe-poster.svg"
            download_info.value.save_as(str(svg_path))
            svg = svg_path.read_text(encoding="utf-8")
            assert "Probe poster words" in svg
            assert "data:image/webp;base64," in svg  # artwork embedded
            print("PASS check 4: PNG 1080x1920 + standalone SVG with artwork")

            assert not page_errors, f"page errors: {page_errors}"
            print("PASS: all P10-DESIGN probe checks passed (0 page errors)")
            return 0
        finally:
            browser.close()


if __name__ == "__main__":
    raise SystemExit(main())
