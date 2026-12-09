"""Standalone browser probe for batch P3-18 (structural retrieval +
link-preserving note ops + guarded writes).

Drives the P3-18 Notebook surfaces end to end in the REAL browser
against a fresh scratch DB with the mock provider (no live keys, no
user data, no live network):

1. isolated source snapshot + fresh sqlite DB + mock provider;
2. open Knowledge > Notebooks, create a notebook, add three linked
   notes (Alpha <- Beta <- Gamma);
3. rename Alpha via the UI preview/apply controls: the preview reports
   1 note to rewrite and 0 dangling references; after apply, Alpha's
   detail shows the new title with Beta as a backlink, and Beta's
   content shows [[Alpha Renamed]] (no [[Alpha]] left);
4. run a structural retrieval from the UI (toggle on): the results
   show the "structural · backlink" chip and the backlink's marker
   text, plus the structural summary line; with the toggle off, no
   structural chip appears;
5. 0 page errors.

Run:
    .venv-linux/bin/python -u tests/e2e/probe_p3_18_structural_notes.py
Screenshots + backend logs land in test-results/p3-18-probe/ (internal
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
ARTIFACTS = ROOT / "test-results" / "p3-18-probe"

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
    with tempfile.TemporaryDirectory(prefix="sangam-p318-") as temporary:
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
            DATABASE_URL=f"sqlite+aiosqlite:///{backend_cwd}/probe.db",
            ALLOWED_ORIGINS=json.dumps([frontend_url, frontend_alias]),
            FEATURE_MCP="false", FEATURE_LEARNING="true",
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


def _ensure_logged_in(page, frontend_url):
    try:
        page.locator("#authUsername").wait_for(state="visible", timeout=3000)
    except Exception:  # noqa: BLE001 — no login form; session restoring
        page.wait_for_selector("#authOverlay.hidden", state="attached", timeout=30000)
        expect(page.locator("#messageInput")).to_be_visible(timeout=30000)
        return
    page.locator("#authUsername").fill("p318probe")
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


def _add_note(page, title, content):
    page.locator("#nbNoteTitle").fill(title)
    page.locator("#nbNoteContent").fill(content)
    page.locator("#nbNoteBtn").click()
    expect(page.locator("#nbNotes", has_text=title)).to_be_visible(timeout=15000)


def _view_note(page, title):
    row = page.locator("#nbNotes .nb-row", has_text=title).first
    row.locator("[data-nb-note-view]").click()
    expect(page.locator("#nbNoteDetail h5", has_text=title)).to_be_visible(
        timeout=15000)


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
            status, _ = _api(backend_url, "/api/auth/register", {
                "username": "p318probe", "password": "Probe-Test-Password-123"})
            assert status in (200, 201), f"register failed: {status}"
            page.goto(frontend_url, wait_until="domcontentloaded", timeout=60000)
            _ensure_logged_in(page, frontend_url)

            # ---- Check 1: Notebooks section + create notebook ----
            print("CHECK 1: Knowledge > Notebooks renders, notebook created")
            _open_tab(page, "knowledge", "button[data-knsection='notebooks']")
            page.locator("button[data-knsection='notebooks']").click()
            expect(page.locator("#nbCreateBtn")).to_be_visible(timeout=15000)
            page.locator("#nbName").fill("P3-18 Probe")
            page.locator("#nbCreateBtn").click()
            expect(page.locator("#nbNoteTitle")).to_be_visible(timeout=15000)
            print("  notebook created and opened")

            # ---- Check 2: linked notes ----
            print("CHECK 2: three linked notes created")
            _add_note(page, "Alpha", "alpha zebrafish topic")
            _add_note(page, "Beta", "beta marker-BETA links [[Alpha]]")
            _add_note(page, "Gamma", "gamma marker-GAMMA links [[Beta]]")
            print("  Alpha <- Beta <- Gamma linked")

            # ---- Check 3: rename preview + apply in the UI ----
            print("CHECK 3: rename Alpha via preview/apply, backlinks updated")
            _view_note(page, "Alpha")
            page.locator("#nbRenameTitle").fill("Alpha Renamed")
            page.locator("#nbRenamePreviewBtn").click()
            preview = page.locator("#nbRenamePreview")
            expect(preview).to_contain_text(
                'will rewrite links in 1 note(s)', timeout=15000)
            expect(preview).to_contain_text("0 dangling reference(s)")
            page.locator("#nbRenameApplyBtn").click()
            expect(page.locator("#nbNoteDetail h5", has_text="Alpha Renamed")
                   ).to_be_visible(timeout=15000)
            expect(page.locator("#nbBacklinks")).to_contain_text("Beta")
            _view_note(page, "Beta")
            detail = page.locator("#nbNoteDetail")
            expect(detail).to_contain_text("[[Alpha Renamed]]")
            assert "[[Alpha]]" not in detail.inner_text(), \
                "old [[Alpha]] link must be gone from Beta after rename"
            print("  preview counted 1 rewrite / 0 dangling; Beta now links "
                  "[[Alpha Renamed]]; Alpha Renamed lists Beta as backlink")

            # ---- Check 4: structural retrieval in the UI ----
            print("CHECK 4: structural retrieval shows labelled expansion")
            page.locator("#nbRetrieveQ").fill("zebrafish")
            page.locator("#nbStructuralToggle").check()
            page.locator("#nbRetrieveBtn").click()
            summary = page.locator("#nbStructuralSummary")
            expect(summary).to_be_visible(timeout=15000)
            assert "Structural context added: 2 note(s)" in summary.inner_text(), \
                f"unexpected structural summary: {summary.inner_text()!r}"
            results = page.locator("#nbRetrieveResults")
            expect(results).to_contain_text("structural · backlink")
            expect(results).to_contain_text("marker-BETA")
            expect(results).to_contain_text("structural · related")
            page.screenshot(path=str(ARTIFACTS / "structural-retrieval.png"))
            print("  structural summary + backlink/related chips + marker text shown")
            page.locator("#nbStructuralToggle").uncheck()
            page.locator("#nbRetrieveBtn").click()
            expect(results).not_to_contain_text("structural ·", timeout=15000)
            print("  toggle off: no structural chips")

            assert not page_errors, f"page errors: {page_errors}"
            print("PASS: all P3-18 probe checks passed")
            return 0
        finally:
            browser.close()


if __name__ == "__main__":
    raise SystemExit(main())
