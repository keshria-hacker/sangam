"""Standalone browser probe for batch P3-10 (diagram import + export).

Drives the P3-10 surfaces end to end in the REAL browser against a fresh
scratch DB with the mock provider (no live keys, no user data):

1. isolated source snapshot + fresh sqlite DB + mock provider;
2. Create > Diagrams opens; the type chooser lists exactly the 5 IR
   types (architecture, sequence, erd, workflow, timeline) — no gantt,
   no pie — and picking one loads its template;
3. paste a Mermaid flowchart, Import pasted source: the import passes
   verification and the preview renders with the nodes/edges;
4. Export SVG (standalone): the download is standalone SVG (XML
   declaration, xmlns, node labels, no external references);
5. Export PNG (2x): the download is a valid PNG at 1600x1200 (2x the
   800x600 SVG canvas);
6. 0 page errors.

Run:
    .venv-linux/bin/python -u tests/e2e/probe_p3_10_diagram_import_export.py
Screenshots + backend logs land in test-results/p3-10-probe/ (internal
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
from PIL import Image
from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
ARTIFACTS = ROOT / "test-results" / "p3-10-probe"

MERMAID_FLOWCHART = """flowchart TD
    A[Start] --> B{Decision?}
    B -- Yes --> C[Done]
    B -- No --> A"""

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
        headers={
            "Content-Type": "application/json",
            **({"Authorization": f"Bearer {token}"} if token else {}),
        },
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


def api_get(page, path):
    return page.evaluate(
        "async (p) => { const {apiGet} = await import('/js/shared/http.js');"
        " return await (await apiGet(p)).json(); }",
        path,
    )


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
    with tempfile.TemporaryDirectory(prefix="sangam-p310-") as temporary:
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
    page.locator("#authUsername").fill("p310probe")
    page.locator("#authPassword").fill("Probe-Test-Password-123")
    page.locator("#authSubmit").click()
    expect(page.locator("#authOverlay")).to_have_class(re.compile("hidden"), timeout=30000)
    expect(page.locator("#messageInput")).to_be_visible(timeout=30000)


def _open_tab(page, tab_id, visible_selector):
    page.evaluate(
        "async (t) => { const {openToolTab} = await import('/js/features/tabs/tabs.js');"
        " openToolTab(t); }",
        tab_id,
    )
    expect(page.locator(visible_selector)).to_be_visible(timeout=15000)


def _confirm_if_shown(page):
    """The Diagrams editor asks before replacing unsaved source; accept
    when the overlay appears, no-op when it does not."""
    try:
        page.locator("[data-confirm-ok]").wait_for(state="visible", timeout=3000)
    except Exception:  # noqa: BLE001 — no confirm dialog; proceed
        return
    page.locator("[data-confirm-ok]").click()
    page.locator('[data-test-id="confirm-overlay"]').wait_for(state="detached", timeout=10000)


def _probe(frontend_url, backend_url, backend) -> int:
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
            status, _ = _api(
                backend_url,
                "/api/auth/register",
                {"username": "p310probe", "password": "Probe-Test-Password-123"},
            )
            assert status in (200, 201), f"register failed: {status}"
            page.goto(frontend_url, wait_until="domcontentloaded", timeout=60000)
            _ensure_logged_in(page, frontend_url)

            # ============ Check 1: type chooser lists only renderable types
            print("CHECK 1: type chooser lists only the 5 renderable IR types")
            _open_tab(page, "create.diagrams", "[data-diag-editor]")
            expect(page.locator("[data-diag-picker] [data-diag-type]")).to_have_count(
                13, timeout=30000
            )  # the Mermaid template catalogue is unchanged
            chooser = page.locator("[data-diag-type-chooser]")
            expect(chooser).to_be_visible(timeout=15000)
            options = wait_until(
                "chooser to load its 5 types",
                lambda: (
                    [
                        o
                        for o in chooser.locator("option").all_inner_texts()
                        if o.strip() and o != "Choose a type…"
                    ]
                    or None
                ),
                timeout=30,
            )
            assert len(options) == 5, f"chooser options: {options}"
            values = chooser.locator("option").evaluate_all("els => els.map(e => e.value)")
            assert values == ["", "architecture", "sequence", "erd", "workflow", "timeline"], (
                f"chooser values: {values}"
            )
            assert "gantt" not in values and "pie" not in values
            print(f"  chooser types: {values[1:]}")

            # Picking a type loads its template (editor starts empty, so
            # no confirm dialog appears).
            chooser.select_option("architecture")
            expect(page.locator("[data-diag-editor]")).to_have_value(
                re.compile(r"flowchart TD"), timeout=15000
            )
            print("  picking 'architecture' loads the flowchart template")

            # ============ Check 2: paste-import a Mermaid flowchart
            print("CHECK 2: paste-import Mermaid flowchart, verification passes")
            page.locator("[data-diag-editor]").fill(MERMAID_FLOWCHART)
            page.locator("[data-diag-import-paste]").click()
            _confirm_if_shown(page)
            expect(page.locator("[data-diag-import-out]")).to_contain_text(
                "passed verification", timeout=30000
            )
            preview = page.locator("[data-diag-preview]")
            expect(preview.locator("svg")).to_be_visible(timeout=30000)
            preview_text = preview.inner_text()
            for label in ("Start", "Decision?", "Done"):
                assert label in preview_text, (
                    f"preview lacks node {label!r}: {preview_text[:300]!r}"
                )
            page.screenshot(path=str(ARTIFACTS / "diagram-imported.png"))
            print("  import passed verification; preview renders all 3 nodes")

            # ============ Check 3: standalone SVG export download
            print("CHECK 3: Export SVG (standalone) downloads standalone SVG")
            with page.expect_download(timeout=30000) as dl_info:
                page.locator("[data-diag-export-svg2]").click()
            svg_bytes = Path(dl_info.value.path()).read_bytes()
            svg = svg_bytes.decode("utf-8")
            assert svg.startswith('<?xml version="1.0" encoding="UTF-8"?>'), svg[:120]
            assert '<svg xmlns="http://www.w3.org/2000/svg"' in svg
            for label in ("Start", "Decision?", "Done", "Yes", "No"):
                assert label in svg, f"exported SVG lacks {label!r}"
            assert "<image" not in svg and "href=" not in svg and "url(" not in svg
            assert "var(" not in svg
            assert svg.count("http://") == 1  # only the xmlns namespace
            print(f"  standalone SVG download OK ({len(svg_bytes)} bytes)")

            # ============ Check 4: PNG (2x) export download
            print("CHECK 4: Export PNG (2x) downloads a valid 2x PNG")
            with page.expect_download(timeout=30000) as dl_info:
                page.locator("[data-diag-export-png2]").click()
            png_bytes = Path(dl_info.value.path()).read_bytes()
            assert png_bytes[:8] == b"\x89PNG\r\n\x1a\n"
            img = Image.open(io.BytesIO(png_bytes))
            assert img.format == "PNG"
            assert img.size == (1600, 1200), f"PNG size: {img.size} (expected 2x 800x600)"
            print(f"  PNG download OK ({len(png_bytes)} bytes, {img.size})")

            # ============ Check 5: chooser switches the template
            print("CHECK 5: chooser switches to the sequence template")
            chooser.select_option("sequence")
            _confirm_if_shown(page)
            expect(page.locator("[data-diag-editor]")).to_have_value(
                re.compile(r"sequenceDiagram"), timeout=15000
            )
            print("  picking 'sequence' loads the sequenceDiagram template")

            assert not page_errors, f"page errors: {page_errors}"
            print("PASS: all P3-10 probe checks passed")
            return 0
        finally:
            browser.close()


if __name__ == "__main__":
    raise SystemExit(main())
