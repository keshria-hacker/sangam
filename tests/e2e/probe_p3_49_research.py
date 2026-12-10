"""Standalone browser probe for batch P3-49 (research pipeline upgrade).

Drives the P3-49 Research surfaces end to end in the REAL browser
against a fresh scratch DB with the mock provider (no live keys, no
user data, no live network — search/fetch are fixture-patched in the
probe BOOT, exactly like tests/test_p3_49_deep_research_pipeline.py):

1. isolated source snapshot + fresh sqlite DB + mock provider;
2. open the Knowledge > Research workspace, assert the depth dial
   (Speed / Balanced / Deep) is present with Balanced selected;
3. run a research job in STANDARD (balanced) mode from the UI;
   assert the results render the per-question sections, the cost
   line (tokens + "cost not reported", never an invented $), the
   filter line (kept/total passages), the mode line ("Standard"),
   and the auto-written cited report;
4. run the same question with the Deep dial from the UI; assert
   the mode line reads "Deep research" and the same cost / filter /
   per-question / cited-report evidence renders;
5. GET /api/research/source-plugins returns the seeded plugin list
   (Sangam web search verified + the two #68 pointers planned);
6. 0 page errors.

Run:
    .venv-linux/bin/python -u tests/e2e/probe_p3_49_research.py
Screenshots + backend logs land in test-results/p3-49-probe/ (internal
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
ARTIFACTS = ROOT / "test-results" / "p3-49-probe"

QUESTION = "What did the Mars rover find?"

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
# P3-49 probe fixtures: the same per-query fake search/fetch as
# tests/test_p3_8_research_pipeline.py — each query returns its own
# fresh sources, so every sub-question gets sources to publish.
import re as _re
import backend.api_routes.memory_research_routes as _rr
def _slug(text):
    return _re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:40]
async def _fake_search(query, *, provider):
    slug = _slug(query)
    return [
        {"title": f"Result about {query}", "url": f"https://example.com/{slug}-a",
         "snippet": f"evidence about {query} findings"},
        {"title": f"Second about {query}", "url": f"https://example.com/{slug}-b",
         "snippet": f"more evidence about {query} findings"},
    ]
async def _fake_fetch(url):
    return "retrieved evidence about the topic with findings and analysis " + url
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


def api_get(page, path):
    return page.evaluate(
        "async (p) => { const {apiGet} = await import('/js/shared/http.js');"
        " return await (await apiGet(p)).json(); }", path)


def main() -> int:
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="sangam-p349-") as temporary:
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
            DATABASE_URL=f"sqlite+aiosqlite:///{snapshot.as_posix()}/probe.db",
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
    page.locator("#authUsername").fill("p349probe")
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
                "username": "p349probe", "password": "Probe-Test-Password-123"})
            assert status in (200, 201), f"register failed: {status}"
            page.goto(frontend_url, wait_until="domcontentloaded", timeout=60000)
            _ensure_logged_in(page, frontend_url)

            # ---- Check 1: Research workspace + depth dial ----
            # P3-49 (D-P49-8): P3-40 replaced the deep-mode toggle
            # with the depth-dial radios (Speed / Balanced / Deep);
            # the old [data-deep-mode] selector matched nothing.
            print("CHECK 1: Research workspace renders, depth dial present")
            _open_tab(page, "knowledge.research", "[data-research-form]")
            form = page.locator("[data-research-form]")
            deep_radio = form.locator('input[name="research-depth"][value="deep"]')
            expect(deep_radio).to_be_visible(timeout=15000)
            assert not deep_radio.is_checked(), "deep dial must default to balanced, not deep"
            run_btn = form.locator("[type='submit']")
            expect(run_btn).to_be_enabled(timeout=30000)
            print("  workspace rendered; depth dial visible, Deep not selected; "
                  "Run enabled (search provider allowed)")

            # ---- Check 2: standard-mode run renders report + cost ----
            print("CHECK 2: standard-mode run renders per-question sections, "
                  "cost line, cited report")
            form.locator("textarea").fill(QUESTION)
            run_btn.click()
            results = page.locator("[data-results]")
            cost_line = page.locator("[data-cost-line]")
            expect(cost_line).to_be_visible(timeout=90000)
            cost_text = cost_line.inner_text()
            assert "Cost:" in cost_text and "tokens" in cost_text, (
                f"cost line missing tokens: {cost_text!r}")
            # P3-49 (D-P49-5): no provider reported a cost for this
            # run, so the line says so — never "$0.0000", which
            # would claim a free run nobody verified.
            assert "cost not reported by the provider" in cost_text, (
                f"cost line must say the cost was not reported: {cost_text!r}")
            assert "$0.0000" not in cost_text, (
                f"cost line must not invent $0: {cost_text!r}")
            print(f"  cost line: {cost_text}")
            expect(results).to_contain_text("Per-question findings", timeout=30000)
            expect(results).to_contain_text("Cited report", timeout=30000)
            mode_line = page.locator("[data-research-mode]")
            expect(mode_line).to_be_visible(timeout=15000)
            assert "Standard" in mode_line.inner_text(), (
                f"mode line is not Standard: {mode_line.inner_text()!r}")
            filter_line = page.locator("[data-filter-line]")
            expect(filter_line).to_be_visible(timeout=15000)
            filter_text = filter_line.inner_text()
            assert "kept" in filter_text and "passages" in filter_text, (
                f"filter line must show kept/total passages: {filter_text!r}")
            print(f"  mode: {mode_line.inner_text()}; "
                  f"filter: {filter_text}")
            page.screenshot(path=str(ARTIFACTS / "research-standard-run.png"))
            print("PASS check 2: standard run rendered per-question sections, "
                  "cost line (cost not reported), cited report, Standard mode line")

            # ---- Check 3: deep-dial run renders Deep mode + same evidence ----
            print("CHECK 3: deep-dial run renders Deep research mode, cost, "
                  "filter, per-question sections, cited report")
            form.locator('input[name="research-depth"][value="deep"]').check()
            run_btn.click()
            cost_line = page.locator("[data-cost-line]")
            expect(cost_line).to_be_visible(timeout=120000)
            cost_text = cost_line.inner_text()
            assert "Cost:" in cost_text and "tokens" in cost_text, (
                f"deep cost line missing tokens: {cost_text!r}")
            assert "cost not reported by the provider" in cost_text, (
                f"deep cost line must say the cost was not reported: {cost_text!r}")
            assert "$0.0000" not in cost_text
            print(f"  deep cost line: {cost_text}")
            expect(results).to_contain_text("Per-question findings", timeout=30000)
            expect(results).to_contain_text("Cited report", timeout=30000)
            mode_line = page.locator("[data-research-mode]")
            expect(mode_line).to_be_visible(timeout=15000)
            assert "Deep research" in mode_line.inner_text(), (
                f"mode line is not Deep research: {mode_line.inner_text()!r}")
            filter_line = page.locator("[data-filter-line]")
            expect(filter_line).to_be_visible(timeout=15000)
            filter_text = filter_line.inner_text()
            assert "kept" in filter_text and "passages" in filter_text, (
                f"filter line must show kept/total passages: {filter_text!r}")
            print(f"  deep mode: {mode_line.inner_text()}; "
                  f"filter: {filter_text}")
            page.screenshot(path=str(ARTIFACTS / "research-deep-run.png"))
            print("PASS check 3: deep run rendered Deep research mode, cost "
                  "line (cost not reported), filter line, per-question "
                  "sections, cited report")

            # ---- Check 4: source-plugins route (API evidence) ----
            print("CHECK 4: GET /api/research/source-plugins seeds")
            plugins = api_get(page, "/research/source-plugins")
            items = plugins.get("plugins") or []
            ids = [p.get("id") for p in items]
            assert "sangam-web-search" in ids, f"own web search missing: {ids}"
            assert len(items) == 3, f"expected 3 seeded plugins, got {ids}"
            by_id = {p["id"]: p for p in items}
            assert by_id["sangam-web-search"]["status"] == "verified"
            assert by_id["scholar-federated"]["status"] == "planned"
            assert by_id["verified-claims"]["status"] == "planned"
            print(f"  plugins: {ids}")

            assert not page_errors, f"page errors: {page_errors}"
            print("PASS: all P3-49 probe checks passed")
            return 0
        finally:
            browser.close()


if __name__ == "__main__":
    raise SystemExit(main())
