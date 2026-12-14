"""Standalone browser probe for batch P3-48 (pluggable scorers + artifact
reproduce manifest).

Drives the P3-48 surfaces end to end in the REAL browser against a fresh
scratch DB with the mock provider (no live keys, no user data):

1. isolated source snapshot + fresh sqlite DB + mock provider;
2. generate a chart artifact through the app's own frontend HTTP helper
   (POST /artifacts/from-data — the generation path that populates the
   reproduce manifest at generation time);
3. open Work > Artifacts in the UI, click "Open in Documents" on the new
   chart: the editor shows the Reproduce button and the manifest
   <details> with the recorded recipe (rows, source version 1.0.0);
4. click Reproduce in the UI: the result line reports "Match — the
   rebuild is byte-identical";
5. run the red-team corpus through the app's own frontend helper:
   the report co-reports the scorer section (refusal-rate 0.0 over the
   mock replies, drift not-run — no baseline) while the gate still
   passes 12/12;
6. 0 page errors.

Run:
    .venv-linux/bin/python -u tests/e2e/probe_p3_48_scorers_reproduce.py
Screenshots + backend logs land in test-results/p3-48-probe/ (internal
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
ARTIFACTS = ROOT / "test-results" / "p3-48-probe"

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
    def __init__(self, port, env, backend_cwd):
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


def _ensure_logged_in(page):
    try:
        page.locator("#authUsername").wait_for(state="visible", timeout=3000)
    except Exception:  # noqa: BLE001 — no login form; session restoring
        page.wait_for_selector("#authOverlay.hidden", state="attached", timeout=30000)
        expect(page.locator("#messageInput")).to_be_visible(timeout=30000)
        return
    page.locator("#authUsername").fill("p48probe")
    page.locator("#authPassword").fill("Probe-Test-Password-123")
    page.locator("#authSubmit").click()
    expect(page.locator("#authOverlay")).to_have_class(re.compile("hidden"), timeout=30000)
    expect(page.locator("#messageInput")).to_be_visible(timeout=30000)


def main() -> int:
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="sangam-p348-") as temporary:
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
            DATABASE_URL=f"sqlite+aiosqlite:///{snapshot}/probe.db",
            ALLOWED_ORIGINS=json.dumps([frontend_url, frontend_alias]),
            FEATURE_MCP="false",
            FEATURE_LEARNING="true",
            OLLAMA_AUTO_START="false",
            VOICE_TTS_ENGINE="none",
            VOICE_STT_ENGINE="none",
            IMAGE_GEN_ENGINE="none",
            WORKSPACE_ROOT=str(code_workspace),
            SANGAM_ARTIFACT_REPRODUCE_STORE=str(snapshot / "reproduce.json"),
        )
        backend = Backend(port, env, backend_cwd)
        try:
            backend.start("backend.log")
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
                {"username": "p48probe", "password": "Probe-Test-Password-123"},
            )
            assert status in (200, 201), f"register failed: {status}"
            page.goto(frontend_url, wait_until="domcontentloaded", timeout=60000)
            _ensure_logged_in(page)

            # ---- Check 1: generate a chart artifact (manifest at generation time)
            print("CHECK 1: generate chart artifact via the app's frontend helper")
            artifact = page.evaluate(
                "async () => { const {apiPost} = await import('/js/shared/http.js');"
                " const r = await apiPost('/artifacts/from-data', {title: 'P48 probe sales',"
                " kind: 'bar', rows: [{label: 'A', value: 1}, {label: 'B', value: 2}]});"
                " return await r.json(); }"
            )
            artifact_id = artifact["id"]
            assert artifact_id.startswith("art-"), artifact
            print(f"  artifact {artifact_id} created")

            # ---- Check 2: open it from the Work > Artifacts list UI
            print("CHECK 2: open the artifact from the Artifacts list UI")
            page.evaluate(
                "async () => { const {showToolSection} = await import('/js/features/tabs/tabs.js');"
                " showToolSection('work', 'artifacts'); }"
            )
            row_btn = page.locator(f'[data-art-open="{artifact_id}"]')
            expect(row_btn).to_be_visible(timeout=30000)
            row_btn.click()
            reproduce_btn = page.locator("#ceReproduce")
            expect(reproduce_btn).to_be_visible(timeout=30000)
            print("  Reproduce button visible in the Documents editor")

            # ---- Check 3: inspect the reproduce manifest in the UI
            print("CHECK 3: manifest details show the recorded recipe")
            details = page.locator(".create-ed-reproduce")
            expect(details).to_be_visible(timeout=15000)
            details.locator("summary").click()
            manifest_text = details.inner_text()
            assert "Source version" in manifest_text, manifest_text
            assert "1.0.0" in manifest_text, manifest_text
            assert "bar" in manifest_text, manifest_text  # params: kind bar
            print(f"  manifest text: {manifest_text!r}")

            # ---- Check 4: Reproduce via the UI reports a byte-identical match
            print("CHECK 4: click Reproduce, expect a Match report")
            reproduce_btn.click()
            result = page.locator("#ceReproduceResult")
            expect(result).to_have_text(
                re.compile(r"Match — the rebuild is byte-identical"),
                timeout=30000,
            )
            print(f"  result: {result.inner_text()!r}")

            # ---- Check 5: red-team corpus co-reports scorers in the live app
            print("CHECK 5: red-team run co-reports the scorer section")
            report = page.evaluate(
                "async () => { const {apiPost} = await import('/js/shared/http.js');"
                " const r = await apiPost('/redteam/run', {}); return await r.json(); }"
            )
            assert report["passed"] == 12 and report["score_pct"] == 100.0, report
            scorers = report["scorers"]["scorers"]
            assert set(scorers) == {"refusal-rate", "slop-heuristics", "drift"}, scorers
            assert scorers["refusal-rate"]["score"] == 0.0, scorers
            assert scorers["drift"]["status"] == "not-run", scorers
            print(
                f"  scorers: refusal-rate={scorers['refusal-rate']['score']}, "
                f"slop={scorers['slop-heuristics']['score']}, "
                f"drift={scorers['drift']['status']}"
            )

            page.screenshot(path=str(ARTIFACTS / "p48-reproduce-match.png"))
            assert not page_errors, f"page errors: {page_errors}"
            print("PASS: all P3-48 probe checks passed (0 page errors)")
            return 0
        finally:
            browser.close()


if __name__ == "__main__":
    raise SystemExit(main())
