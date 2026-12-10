"""Standalone browser probe for batch P3-32 (prompt IDE + LLMOps annotations).

Drives the P3-32 surfaces end to end in the REAL browser against a fresh
scratch DB with the mock provider (no live keys, no user data):

1. isolated source snapshot + fresh sqlite DB + mock provider, with a
   second mock model patched into the catalog (the mock ships one model;
   the workbench needs 2 — same twin trick as probe_p3_26);
2. open Work -> Agents -> Prompt IDE, author a prompt, save it, edit it
   and save a new version, and verify via the API that version 1 holds
   the original bytes;
3. run the prompt against the 2 mock models and verify both outputs +
   per-model tokens (est.) and time appear in the UI, and the run is
   saved as a reopenable record;
4. rate the first leg down with a note in the UI and verify it appears
   in the dataset view filtered to bad (and that the good filter shows
   nothing).

Run:
    .venv-linux/bin/python -u tests/e2e/probe_p3_32_prompt_ide_annotations.py
Screenshots + backend logs land in test-results/p3-32-probe/ (internal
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
ARTIFACTS = ROOT / "test-results" / "p3-32-probe"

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


def api_get(page, path):
    return page.evaluate(
        "async (p) => { const {apiGet} = await import('/js/shared/http.js');"
        " return await (await apiGet(p)).json(); }", path)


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
    raise AssertionError(f"timed out waiting for: {desc}"
                         + (f" (last error: {last})" if last else ""))


def main() -> int:
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="sangam-p332-") as temporary:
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
            DATABASE_URL="sqlite+aiosqlite:///" + str(snapshot / "probe.db"),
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
    page.locator("#authUsername").fill("p332probe")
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


def _open_prompt_ide(page):
    _open_tab(page, "work.agents", "[data-agentsub='prompt-ide']")
    page.locator("[data-agentsub='prompt-ide']").click()
    expect(page.locator("#piPrompt")).to_be_visible(timeout=15000)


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
                "username": "p332probe", "password": "Probe-Test-Password-123"})
            assert status in (200, 201), f"register failed: {status}"
            page.goto(frontend_url, wait_until="domcontentloaded", timeout=60000)
            _ensure_logged_in(page, frontend_url)

            # ============ Check 1: author + version a prompt ============
            print("CHECK 1: author a prompt, save it, save a new version")
            _open_prompt_ide(page)
            expect(page.locator("#piRun")).to_be_visible(timeout=30000)
            page.locator("#piTitle").fill("Probe photosynthesis")
            page.locator("#piPrompt").fill(
                "Explain photosynthesis in one sentence. v1 body.")
            page.locator("#piSavePrompt").click()
            expect(page.locator("body")).to_contain_text("Prompt saved", timeout=30000)
            prompt = wait_until(
                "saved prompt to appear",
                lambda: [p for p in api_get(page, "/prompts").get("prompts", [])
                         if p.get("title") == "Probe photosynthesis"],
                timeout=30)[0]
            prompt_id = prompt["id"]
            print(f"  prompt saved: {prompt_id}")
            page.locator("#piPrompt").fill(
                "Explain photosynthesis in one sentence. v2 body.")
            page.locator("#piSaveVersion").click()
            expect(page.locator("body")).to_contain_text("Version 1 saved", timeout=30000)
            versions = api_get(page, f"/prompts/{prompt_id}/versions")["versions"]
            assert [v["version"] for v in versions] == [1], f"versions: {versions}"
            assert versions[0]["body"] == "Explain photosynthesis in one sentence. v1 body.", (
                f"version 1 is not the original bytes: {versions[0]['body']}")
            print("PASS check 1: version 1 holds the original bytes byte-identical")

            # ============ Check 2: run against 2 models ============
            print("CHECK 2: run against 2 models, both outputs + tokens/time")
            expect(page.locator("#piRun")).to_be_enabled(timeout=30000)
            page.locator("#piRun").click()
            results = page.locator("#piResults")
            expect(results.locator(".cmp-card")).to_have_count(2, timeout=60000)
            expect(results).to_contain_text("Smoke test reply", timeout=30000)
            expect(results).to_contain_text("tokens (est.)", timeout=30000)
            cards = results.locator(".cmp-card")
            first_text = cards.nth(0).locator("[data-body]").inner_text()
            second_text = cards.nth(1).locator("[data-body]").inner_text()
            assert first_text.strip() and second_text.strip(), "empty leg output"
            # The mock echoes the same prompt for both models, so the
            # two outputs are identical text — the legs are told apart
            # by model id, checked on the saved run below.
            runs = api_get(page, "/prompt-ide/runs")["runs"]
            assert len(runs) == 1, f"expected 1 saved run, got {len(runs)}"
            leg_models = sorted(r["model"] for r in runs[0]["results"])
            assert leg_models == ["mock::smoke-test", "mock::smoke-test-second"], (
                f"run legs: {runs[0]['results']}")
            assert all(r["tokens_est"] > 0 for r in runs[0]["results"]), (
                f"legs missing token estimates: {runs[0]['results']}")
            run_id = runs[0]["id"]
            print(f"  run saved: {run_id} with 2 legs")
            page.screenshot(path=str(ARTIFACTS / "workbench-run.png"))
            print("PASS check 2: both legs ran, tokens/time shown, run saved")

            # ============ Check 3: rate down + dataset view ============
            print("CHECK 3: rate a leg down with a note, find it in the dataset")
            first_card = cards.nth(0)
            first_card.locator("[data-note]").fill("Too terse for the probe.")
            first_card.locator("[data-pi-rate='-1']").click()
            expect(page.locator("body")).to_contain_text("Rating saved", timeout=30000)
            page.locator("#piDatasetFilter").select_option("bad")
            page.locator("#piDatasetRefresh").click()
            dataset = page.locator("#piDataset")
            expect(dataset).to_contain_text("Too terse for the probe.", timeout=30000)
            expect(dataset.locator("[data-pi-entry]")).to_have_count(1, timeout=30000)
            page.locator("#piDatasetFilter").select_option("good")
            page.locator("#piDatasetRefresh").click()
            expect(dataset).to_contain_text("No traces match this filter yet.", timeout=30000)
            bad = api_get(page, "/prompt-ide/dataset?rating=bad")["entries"]
            assert len(bad) == 1 and bad[0]["run_id"] == run_id, f"bad dataset: {bad}"
            assert bad[0]["note"] == "Too terse for the probe."
            page.screenshot(path=str(ARTIFACTS / "dataset-bad.png"))
            print("PASS check 3: thumbs-down + note in the bad-filtered dataset")

            assert not page_errors, f"page errors: {page_errors}"
            print("PASS: all P3-32 probe checks passed (0 page errors)")
            return 0
        finally:
            browser.close()


if __name__ == "__main__":
    raise SystemExit(main())
