"""Standalone browser probe for batch P3-27 (pixel-native RAG, stage 1:
read-page-as-screenshot tool, reference #87 PixelRAG).

Drives the P3-27 surfaces end to end in the REAL browser against a fresh
scratch DB with the mock provider (no live keys, no user data, no live
network except the probe's own loopback page server):

1. isolated source snapshot + fresh sqlite DB + mock provider; the real
   Node driver runs from the snapshot (node_modules symlinked from the
   main checkout, the P3-17 pattern);
2. a real local page with a tall table (Q3 revenue 4.2M) served on
   127.0.0.1 — the probe backend's BOOT patches validate_url to allow
   ONLY this loopback page server (test-only; the unpatched SSRF
   rejection is proven by tests/test_p3_27_pixel_rag.py);
3. POST /api/research/pixel-read for that page: the REAL Chromium render
   produces real PNG tiles (decoded and dimension-checked here) and the
   endpoint honestly reports no_vision_model — the mock provider cannot
   do vision, so no vision text is invented and the number 4.2M appears
   nowhere in the response;
4. run a research job from the UI with the pixel-read checkbox ticked:
   the job completes, the source carries pixel metadata (status
   no_vision_model, tiles >= 2) and the Sources list shows the honest
   "Pixel read no vision model — fell back to extracted text." line;
   the thin text stays thin — no number invented;
5. POST /api/image/caption with a tile PNG: the caption stays
   awaiting_vision_model (no model configured);
6. 0 page errors.

What this probe does NOT prove (by design — see the batch file): that a
vision model reads the number off the tile. The mock provider cannot do
vision; the vision plumbing (an injected vision_fn returns the number
and it lands in the source + learnings) is proven by
tests/test_p3_27_pixel_rag.py. This probe proves the REAL render and the
honest degrade path.

Run:
    .venv-linux/bin/python -u tests/e2e/probe_p3_27_pixel_rag.py
Screenshots + backend logs land in test-results/p3-27-probe/ (internal
verification only; nothing is sent anywhere).
"""
from __future__ import annotations

import base64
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
from contextlib import suppress
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from cryptography.fernet import Fernet
from PIL import Image
from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
ARTIFACTS = ROOT / "test-results" / "p3-27-probe"

QUESTION = "What was Q3 revenue?"
THIN_TEXT = "Quarterly report — see the table on the page."


def _table_page() -> str:
    rows = "\n".join(
        f"<tr><td>Q{i}</td><td>{(i * 1.4):.1f}M</td><td>{100 + i * 7}</td></tr>"
        for i in range(1, 31)
    )
    # Q3's row carries the number the text extraction loses: the real
    # table says 4.2M; the row generator above says 4.2M for i=3 too
    # (3 * 1.4 = 4.2) — the number is visible in the tile, never in
    # the thin text the research fetch returns.
    return f"""<!doctype html>
<html><head><meta charset="utf-8"><title>Quarterly report</title>
<style>body {{ font-family: sans-serif; margin: 40px; }}
table {{ border-collapse: collapse; width: 100%; }}
th, td {{ border: 1px solid #888; padding: 14px 18px; font-size: 22px; }}
h1 {{ font-size: 40px; }}</style></head>
<body><h1>Quarterly Report — Revenue by Quarter</h1>
<p>Full-year performance across all regions. See the table below.</p>
<table><tr><th>Quarter</th><th>Revenue</th><th>Units</th></tr>
{rows}</table>
<p>All figures in USD millions. Audited.</p></body></html>"""


BOOT = """
import faulthandler; faulthandler.enable()
from unittest.mock import AsyncMock
import backend.providers.ollama as local_provider
local_provider.OllamaProvider.list_models = AsyncMock(return_value=[])
from backend import providers
providers.fetch_ollama_models = AsyncMock(return_value=[])
from backend.providers import model_discovery
model_discovery._ollama_reachable = AsyncMock(return_value=False)
from backend.providers import mock_provider
orig = mock_provider.mock_model_info
def _mock_info():
    m = orig(); m.capabilities.tools = True; return m
mock_provider.mock_model_info = _mock_info
# P3-27 probe fixtures.
# (a) No vision model in this environment: the mock provider cannot do
# vision, so default_model_id resolves to nothing and the pixel path
# honestly reports no_vision_model (never a fabricated reading).
import backend.llm as _llm
_llm.default_model_id = AsyncMock(return_value=None)
# (b) SSRF test-only allowance: the probe's own loopback page server.
# Production validate_url rejects loopback; the unpatched rejection is
# proven by tests/test_p3_27_pixel_rag.py.
import backend.ingest_url as _iu
_orig_validate = _iu.validate_url
def _probe_validate(url):
    if url.startswith("{page_url}"):
        return "127.0.0.1"
    return _orig_validate(url)
_iu.validate_url = _probe_validate
# (c) Research fixtures (P3-8 pattern): the search returns the local
# table page; the text fetch returns thin text WITHOUT the table number.
import backend.api_routes.memory_research_routes as _rr
async def _fake_search(query, *, provider):
    return [{"title": "Quarterly report", "url": "{page_url}",
             "snippet": "Quarterly report (table inside)"}]
async def _fake_fetch(url):
    return "Quarterly report \\u2014 see the table on the page."
_rr._default_search = _fake_search
_rr._default_fetch = _fake_fetch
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
    """The probe backend: start, graceful stop."""

    def __init__(self, snapshot, port, env, backend_cwd, boot):
        self.snapshot = snapshot
        self.port = port
        self.env = env
        self.cwd = backend_cwd
        self.boot = boot
        self.proc = None
        self.log_handle = None

    def start(self, log_name):
        self.log_handle = (ARTIFACTS / log_name).open("w", encoding="utf-8")
        self.proc = subprocess.Popen(
            [sys.executable, "-u", "-c", self.boot],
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


def _find_node_modules():
    """playwright-core for the real Node driver. The driver resolves
    it by walking up from its own path, so the snapshot needs a
    node_modules dir at its root. The worktree has none; the main
    checkout does."""
    candidates = [
        Path.home() / "workspace" / "sangam" / "node_modules",
        ROOT / "node_modules",
    ]
    for candidate in candidates:
        if (candidate / "playwright-core").is_dir():
            return candidate
    return None


def main() -> int:
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    node_modules = _find_node_modules()
    if node_modules is None:
        print("FAIL: no node_modules/playwright-core found — the real "
              "driver cannot run from a snapshot")
        return 1
    with tempfile.TemporaryDirectory(prefix="sangam-p327-") as temporary:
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
        # The real driver imports playwright-core by walking up from
        # its own path; point the snapshot root at the real tree's
        # node_modules (read-only symlink, nothing is installed).
        (snapshot / "node_modules").symlink_to(
            node_modules, target_is_directory=True)
        # Local fixture page (tall table) on 127.0.0.1.
        fixture_dir = snapshot / "fixture"
        fixture_dir.mkdir()
        (fixture_dir / "table.html").write_text(_table_page(), encoding="utf-8")
        fixture = ThreadingHTTPServer(
            ("127.0.0.1", 0),
            functools.partial(QuietHandler, directory=str(fixture_dir)))
        threading.Thread(target=fixture.serve_forever, daemon=True).start()
        page_url = f"http://127.0.0.1:{fixture.server_port}/table.html"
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
            OLLAMA_AUTO_START="false",
            VOICE_TTS_ENGINE="none", VOICE_STT_ENGINE="none",
            IMAGE_GEN_ENGINE="none",
            WORKSPACE_ROOT=str(code_workspace))
        boot = BOOT.replace("{port}", str(port)).replace("{page_url}", page_url)
        backend = Backend(snapshot, port, env, backend_cwd, boot)
        try:
            backend.start("backend.log")
            return _probe(frontend_url, backend_url, page_url)
        finally:
            backend.stop()
            frontend.shutdown()
            frontend.server_close()
            fixture.shutdown()
            fixture.server_close()


def _ensure_logged_in(page, frontend_url):
    try:
        page.locator("#authUsername").wait_for(state="visible", timeout=3000)
    except Exception:  # noqa: BLE001 — no login form; session restoring
        page.wait_for_selector("#authOverlay.hidden", state="attached", timeout=30000)
        expect(page.locator("#messageInput")).to_be_visible(timeout=30000)
        return
    page.locator("#authUsername").fill("p327probe")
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


def _probe(frontend_url, backend_url, page_url) -> int:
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
            status, creds = _api(backend_url, "/api/auth/register", {
                "username": "p327probe", "password": "Probe-Test-Password-123"})
            assert status in (200, 201), f"register failed: {status}"
            token = creds["access_token"]
            csrf = creds.get("csrf_token", "")
            headers = {"Authorization": f"Bearer {token}", "X-CSRF-Token": csrf,
                       "Content-Type": "application/json"}
            # Pixel RAG on for this probe user (off by default).
            settings_resp = page.request.put(
                backend_url + "/api/user/settings",
                data=json.dumps({"settings": {"pixelRagEnabled": True}}),
                headers=headers, timeout=60000)
            assert settings_resp.status == 200, (
                f"enabling pixel RAG failed: {settings_resp.status} "
                f"{settings_resp.text()}")

            # ---- Check 1: pixel-read renders REAL tiles, honestly unavailable ----
            print("CHECK 1: POST /research/pixel-read renders the real page")
            resp = page.request.post(
                backend_url + "/api/research/pixel-read",
                data=json.dumps({"url": page_url, "question": QUESTION}),
                headers=headers, timeout=180000)
            assert resp.status == 200, f"pixel-read failed: {resp.status} {resp.text()}"
            body = resp.json()
            assert body["status"] == "no_vision_model", (
                f"expected honest no_vision_model, got: {body['status']!r}")
            assert body["vision_text"] is None
            assert "4.2M" not in json.dumps(body), (
                "the table number must not appear anywhere without a vision model")
            tiles = body["tiles"]
            assert body["tile_count"] >= 2, (
                f"tall table page must render >= 2 tiles, got {body['tile_count']}")
            assert len(tiles) == body["tile_count"]
            for tile in tiles:
                raw = base64.b64decode(tile["image_b64"])
                with Image.open(io.BytesIO(raw)) as img:
                    assert img.format == "PNG", f"tile is not a PNG: {img.format}"
                    assert img.size[0] == 1280, f"tile width: {img.size}"
                    assert img.size[1] > 0
            # Tiles differ from each other (a real page, not one blank image).
            assert len({t["sha256"] for t in tiles}) == len(tiles), (
                "tiles must not be identical copies")
            print(f"  real render: {body['tile_count']} tiles, "
                  f"page {body['page_width']}x{body['page_height']}, "
                  "status no_vision_model, no number invented")
            tile_b64 = tiles[0]["image_b64"]

            # ---- Check 2: caption slot stays honest without a model ----
            print("CHECK 2: POST /image/caption stays awaiting_vision_model")
            resp = page.request.post(
                backend_url + "/api/image/caption",
                data=json.dumps({"image_b64": tile_b64,
                                 "alt": "Quarterly revenue table"}),
                headers=headers, timeout=60000)
            assert resp.status == 200, f"caption failed: {resp.status} {resp.text()}"
            cap = resp.json()
            assert cap["caption"] is None
            assert cap["caption_status"] == "awaiting_vision_model"
            print("  caption None, status awaiting_vision_model")

            page.goto(frontend_url, wait_until="domcontentloaded", timeout=60000)
            _ensure_logged_in(page, frontend_url)

            # ---- Check 3: research job from the UI with pixel-read ticked ----
            print("CHECK 3: UI research run with pixel-read ticked")
            _open_tab(page, "knowledge.research", "[data-research-form]")
            form = page.locator("[data-research-form]")
            pixel_toggle = form.locator("[data-pixel-read]")
            expect(pixel_toggle).to_be_visible(timeout=15000)
            assert not pixel_toggle.is_checked(), "pixel-read must default off"
            pixel_toggle.check()
            form.locator("textarea").fill(QUESTION)
            form.locator("[type='submit']").click()
            results = page.locator("[data-results]")
            # The run includes a real Chromium render: allow a long time.
            expect(results).to_contain_text(
                "Pixel read no vision model", timeout=180000)
            expect(results).to_contain_text("Sources", timeout=30000)
            # Sources + Source notes live in collapsed <details>, so
            # assert via textContent (to_contain_text), not inner_text.
            expect(results).to_contain_text(THIN_TEXT, timeout=30000)
            assert "4.2M" not in (results.text_content() or ""), (
                "the table number must not appear in the UI without a vision model")
            print("  UI shows the honest pixel line; thin text kept, no number invented")
            page.screenshot(path=str(ARTIFACTS / "research-pixel-run.png"))

            assert not page_errors, f"page errors: {page_errors}"
            print("PASS: all P3-27 probe checks passed")
            return 0
        finally:
            browser.close()


if __name__ == "__main__":
    raise SystemExit(main())
