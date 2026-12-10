"""Standalone browser probe for batch P3-24 (annotated SVG overlays).

Drives the P3-24 surfaces end to end in the REAL browser against a fresh
scratch DB with the mock provider (no live keys, no user data):

1. isolated source snapshot + fresh sqlite DB + mock provider;
2. upload a real 800x600 PNG (three shapes to point at) via
   POST /api/media/upload, fetch its grid, save a 3-stroke overlay
   (arrow + outline + label) grounded in that grid token;
3. create a chat + user message, attach the image to the message
   (probe setup writes media_json directly — the viewer path under
   test is the real attachment route), then open the real attachment
   viewer in the browser;
4. the image renders with a real SVG overlay: 3 strokes, labels
   legible, strokes aligned to the image at its displayed size
   (SVG box == image content box within 2px);
5. toggle hides/shows the overlay; clicking a label highlights its
   stroke;
6. review mode: Label tool + click on the image + inline label form
   adds a 4th stroke, persisted through the API;
7. 0 page errors.

Run:
    .venv-linux/bin/python -u tests/e2e/probe_p3_24_image_overlays.py
Screenshots + backend logs land in test-results/p3-24-probe/ (internal
verification only; nothing is sent anywhere).
"""

from __future__ import annotations

import functools
import io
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
import urllib.parse
import urllib.request
from contextlib import suppress
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from cryptography.fernet import Fernet
from PIL import Image, ImageDraw
from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
ARTIFACTS = ROOT / "test-results" / "p3-24-probe"


def _make_png() -> bytes:
    """A real 800x600 image: rectangle, ellipse, baseline to point at."""
    image = Image.new("RGB", (800, 600), "white")
    draw = ImageDraw.Draw(image)
    draw.rectangle([100, 100, 300, 250], outline="black", width=3)
    draw.ellipse([450, 120, 650, 320], outline="black", width=3)
    draw.line([(100, 500), (700, 500)], fill="black", width=3)
    out = io.BytesIO()
    image.save(out, format="PNG")
    return out.getvalue()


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


def _api(backend_url, path, data=None, token=None, headers=None):
    req = urllib.request.Request(
        backend_url + path,
        data=json.dumps(data).encode() if data is not None else None,
        headers={
            "Content-Type": "application/json",
            **({ "Authorization": f"Bearer {token}"} if token else {}),
            **(headers or {}),
        },
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(req, timeout=30) as resp:
        return resp.status, json.loads(resp.read() or b"{}")


def _api_bytes(backend_url, path, token=None):
    req = urllib.request.Request(
        backend_url + path,
        headers={**({"Authorization": f"Bearer {token}"} if token else {})},
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(req, timeout=30) as resp:
        return resp.status, resp.read()


def _multipart(backend_url, path, filename, data, token):
    boundary = "----probe-boundary-324"
    body = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'
        "Content-Type: image/png\r\n\r\n"
    ).encode() + data + f"\r\n--{boundary}--\r\n".encode()
    req = urllib.request.Request(
        backend_url + path,
        data=body,
        headers={
            "Content-Type": f"multipart/form-data; boundary={boundary}",
            "Authorization": f"Bearer {token}",
        },
        method="POST",
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(req, timeout=30) as resp:
        return resp.status, json.loads(resp.read() or b"{}")


class Backend:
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
            cwd=self.cwd,
            env=self.env,
            stdout=self.log_handle,
            stderr=subprocess.STDOUT,
        )
        self.wait_ready()

    def wait_ready(self, timeout=120):
        backend_url = f"http://127.0.0.1:{self.port}"
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self.proc.poll() is not None:
                raise RuntimeError(f"backend exited {self.proc.returncode} during start")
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


def wait_until(desc, fn, timeout=60, interval=0.5):
    deadline = time.monotonic() + timeout
    last = None
    while time.monotonic() < deadline:
        try:
            value = fn()
        except Exception as exc:  # noqa: BLE001 — poll until timeout
            last = exc
            value = None
        if value:
            return value
        time.sleep(interval)
    raise AssertionError(
        f"timed out waiting for: {desc}" + (f" (last error: {last})" if last else "")
    )


def main() -> int:
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="sangam-p324-") as temporary:
        snapshot = Path(temporary)
        paths = (
            subprocess.check_output(["git", "ls-files", "-z", "mainfiles"], cwd=ROOT)
            .decode()
            .split("\0")
        )
        new_paths = (
            subprocess.check_output(
                [
                    "git",
                    "ls-files",
                    "--others",
                    "--exclude-standard",
                    "-z",
                    "mainfiles/frontend/js",
                    "mainfiles/backend",
                ],
                cwd=ROOT,
            )
            .decode()
            .split("\0")
        )
        paths.extend(p for p in new_paths if p.endswith((".py", ".js")))
        for relative in filter(None, dict.fromkeys(paths)):
            source = ROOT / relative
            if source.is_file():
                dest = snapshot / relative
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, dest)
        frontend = ThreadingHTTPServer(
            ("127.0.0.1", 0),
            functools.partial(QuietHandler, directory=str(snapshot / "mainfiles/frontend")),
        )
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
        env = {
            k: v
            for k, v in os.environ.items()
            if k.upper()
            in {
                "PATH",
                "SYSTEMROOT",
                "WINDIR",
                "TEMP",
                "TMP",
                "USERPROFILE",
                "APPDATA",
                "LOCALAPPDATA",
                "HOME",
            }
        }
        env.update(
            TEST_MODE="1",
            SANGAM_MOCK_PROVIDER="1",
            PYTHONUNBUFFERED="1",
            PYTHONPATH=str(snapshot / "mainfiles"),
            MASTER_KEY=Fernet.generate_key().decode(),
            DATABASE_URL=f"sqlite+aiosqlite:///{snapshot.as_posix()}/probe.db",
            ALLOWED_ORIGINS=json.dumps([frontend_url, frontend_alias]),
            FEATURE_MCP="false",
            FEATURE_LEARNING="true",
            OLLAMA_AUTO_START="false",
            VOICE_TTS_ENGINE="none",
            VOICE_STT_ENGINE="none",
            IMAGE_GEN_ENGINE="none",
            WORKSPACE_ROOT=str(code_workspace),
        )
        backend = Backend(snapshot, port, env, backend_cwd)
        try:
            backend.start("backend.log")
            return _probe(frontend_url, backend_url, backend, snapshot)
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
    page.locator("#authUsername").fill("p324probe")
    page.locator("#authPassword").fill("Probe-Test-Password-123")
    page.locator("#authSubmit").click()
    expect(page.locator("#authOverlay")).to_have_class(re.compile("hidden"), timeout=30000)
    expect(page.locator("#messageInput")).to_be_visible(timeout=30000)


def _probe(frontend_url, backend_url, backend, snapshot) -> int:
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            context = browser.new_context(
                viewport={"width": 1280, "height": 900},
                service_workers="block",
                accept_downloads=True,
            )
            page = context.new_page()
            page_errors: list[str] = []
            page.on("pageerror", lambda err: page_errors.append(str(err)))
            page.route(
                "**/*",
                lambda route: (
                    route.continue_()
                    if route.request.url.startswith((frontend_url + "/", backend_url + "/"))
                    else route.abort()
                ),
            )
            context.add_init_script(
                "if (window === window.top) localStorage.setItem('sangam-api-base', "
                f"{json.dumps(backend_url + '/api')});"
            )
            status, auth = _api(
                backend_url,
                "/api/auth/register",
                {"username": "p324probe", "password": "Probe-Test-Password-123"},
            )
            assert status in (200, 201), f"register failed: {status}"
            token = auth["access_token"]
            csrf = auth["csrf_token"]
            headers = {"X-CSRF-Token": csrf}

            # ============ Setup: upload image, grid, 3-stroke overlay
            print("SETUP: upload a real PNG, ground a 3-stroke overlay in its grid")
            status, media = _multipart(backend_url, "/api/media/upload", "shapes.png", _make_png(), token)
            assert status == 200, f"upload failed: {status} {media}"
            media_id = media["id"]
            status, grid = _api(backend_url, f"/api/images/{media_id}/grid", token=token)
            assert status == 200, f"grid failed: {status}"
            assert (grid["width"], grid["height"]) == (800, 600)
            assert (grid["cols"], grid["rows"]) == (40, 30)
            strokes = [
                {"id": "a1", "kind": "arrow", "points": [[100, 100], [300, 200]], "label": "Start here"},
                {"id": "o1", "kind": "outline", "points": [[450, 120], [650, 320]], "label": "Dial"},
                {"id": "l1", "kind": "label", "points": [[500, 500]], "label": "Baseline"},
            ]
            status, saved = _api(
                backend_url,
                f"/api/images/{media_id}/overlays",
                {"strokes": strokes, "grid_token": grid["grid_token"]},
                token=token,
                headers=headers,
            )
            assert status == 200, f"overlay save failed: {status} {saved}"
            assert [s["id"] for s in saved["strokes"]] == ["a1", "o1", "l1"]

            # Chat + message referencing the image (probe setup: the
            # viewer path under test is the real attachment route).
            status, chat = _api(
                backend_url,
                "/api/chats",
                {"title": "P3-24 probe", "model": "mock::smoke-test"},
                token=token,
                headers=headers,
            )
            assert status in (200, 201), f"chat create failed: {status} {chat}"
            chat_id = chat["id"]
            status, appended = _api(
                backend_url,
                f"/api/chats/{chat_id}/messages",
                {"messages": [{"role": "user", "content": "What is in this image?"}]},
                token=token,
                headers=headers,
            )
            assert status == 200, f"append failed: {status} {appended}"
            message_id = appended["message_ids"][0]
            db_path = snapshot / "probe.db"
            conn = sqlite3.connect(db_path)
            try:
                conn.execute(
                    "UPDATE messages SET media_json = ? WHERE id = ?",
                    (json.dumps([media]), message_id),
                )
                assert conn.execute(
                    "SELECT changes()"
                ).fetchone()[0] == 1, "message media_json update hit 0 rows"
                conn.commit()
            finally:
                conn.close()
            print(f"  media {media_id} attached to message {message_id}")

            page.goto(frontend_url, wait_until="domcontentloaded", timeout=60000)
            _ensure_logged_in(page, frontend_url)

            # ============ Check 1: image + overlay render in the viewer
            print("CHECK 1: attachment viewer renders the image with its overlay")
            page.evaluate(
                """async (sel) => {
                  const { openChatAttachmentWorkspace } = await import('/js/features/tabs/tabs.js');
                  openChatAttachmentWorkspace(sel);
                }""",
                {"chatId": chat_id, "messageId": message_id, "attachmentId": media_id, "kind": "image"},
            )
            overlay_svg = page.locator("[data-overlay-svg]")
            expect(overlay_svg).to_be_visible(timeout=30000)
            expect(page.locator('[data-overlay-stroke="a1"]')).to_have_count(1, timeout=15000)
            expect(page.locator('[data-overlay-stroke="o1"]')).to_have_count(1)
            expect(page.locator('[data-overlay-stroke="l1"]')).to_have_count(1)
            overlay_text = overlay_svg.evaluate("el => el.textContent")
            for label in ("Start here", "Dial", "Baseline"):
                assert label in overlay_text, f"overlay lacks label {label!r}: {overlay_text[:200]!r}"
            labels = page.locator("[data-overlay-stroke-label]")
            expect(labels).to_have_count(3, timeout=15000)
            page.screenshot(path=str(ARTIFACTS / "overlay-on.png"))
            print("  3 strokes + 3 labels render over the image")

            # ============ Check 2: strokes align to the displayed image
            print("CHECK 2: overlay aligns to the image at its displayed size")
            boxes = page.evaluate(
                """() => {
                  const img = document.querySelector('.chat-attachment-view .image-overlay-wrap img');
                  const svg = document.querySelector('[data-overlay-svg]');
                  const r = img.getBoundingClientRect();
                  const s = svg.getBoundingClientRect();
                  const scale = Math.min(r.width / img.naturalWidth, r.height / img.naturalHeight);
                  const dw = img.naturalWidth * scale;
                  const dh = img.naturalHeight * scale;
                  return {
                    imgBox: { x: r.left + (r.width - dw) / 2, y: r.top + (r.height - dh) / 2, w: dw, h: dh },
                    svgBox: { x: s.left, y: s.top, w: s.width, h: s.height },
                  };
                }"""
            )
            for key in ("x", "y", "w", "h"):
                diff = abs(boxes["imgBox"][key] - boxes["svgBox"][key])
                assert diff <= 2, f"overlay misaligned on {key}: {boxes}"
            print(f"  SVG box == image content box (max diff 2px): {boxes['svgBox']}")

            # ============ Check 3: toggle hides / shows the overlay
            print("CHECK 3: toggle hides and shows the overlay")
            toggle = page.locator("[data-overlay-toggle]")
            toggle.click()
            expect(overlay_svg).to_be_hidden(timeout=10000)
            expect(toggle).to_have_text("Show annotations")
            toggle.click()
            expect(overlay_svg).to_be_visible(timeout=10000)
            expect(toggle).to_have_text("Hide annotations")
            print("  toggle works both ways")

            # ============ Check 4: clicking a label highlights its stroke
            print("CHECK 4: label click highlights its stroke")
            page.locator('[data-overlay-stroke-label="o1"]').click()
            expect(page.locator('[data-overlay-stroke="o1"].image-overlay-active')).to_have_count(1)
            print("  'Dial' label highlights the outline stroke")

            # ============ Check 5: review mode adds a stroke, persisted
            print("CHECK 5: review mode adds a label stroke, persisted via the API")
            page.locator('[data-overlay-tool="label"]').click()
            # Click at 20% / 80% of the image CONTENT box (letterbox
            # compensated, same math as the overlay renderer).
            point = page.evaluate(
                """() => {
                  const img = document.querySelector('.chat-attachment-view .image-overlay-wrap img');
                  const r = img.getBoundingClientRect();
                  const scale = Math.min(r.width / img.naturalWidth, r.height / img.naturalHeight);
                  const dw = img.naturalWidth * scale;
                  const dh = img.naturalHeight * scale;
                  const ox = r.left + (r.width - dw) / 2;
                  const oy = r.top + (r.height - dh) / 2;
                  return { x: ox + dw * 0.2, y: oy + dh * 0.8 };
                }"""
            )
            page.mouse.click(point["x"], point["y"])
            form_input = page.locator(".image-overlay-label-input")
            expect(form_input).to_be_visible(timeout=10000)
            form_input.fill("Review note")
            page.locator(".image-overlay-label-form button", has_text="Save annotation").click()
            expect(page.locator("[data-overlay-stroke-label]")).to_have_count(4, timeout=15000)
            overlay = page.evaluate(
                "async (mid) => { const {apiGet} = await import('/js/shared/http.js');"
                " return await (await apiGet(`/images/${mid}/overlays`)).json(); }",
                media_id,
            )
            assert len(overlay["strokes"]) == 4, f"strokes after review add: {overlay['strokes']}"
            added = overlay["strokes"][3]
            assert added["kind"] == "label" and added["label"] == "Review note"
            assert 150 <= added["points"][0][0] <= 250 and 750 <= added["points"][0][1] <= 850, (
                f"review stroke landed at unexpected coords: {added['points']}"
            )
            page.screenshot(path=str(ARTIFACTS / "overlay-review-added.png"))
            print(f"  review label saved at {added['points']} (4 strokes total)")

            assert not page_errors, f"page errors: {page_errors}"
            print("PASS: all P3-24 probe checks passed")
            return 0
        finally:
            browser.close()


if __name__ == "__main__":
    raise SystemExit(main())
