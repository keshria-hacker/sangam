"""Standalone browser probe for batch P3-45 (declarative setup presets).

Drives the P3-45 surfaces end to end in the REAL browser against a
fresh scratch DB (no live keys, no user data):

1. isolated source snapshot + fresh sqlite DB + mock provider;
2. Settings -> Setup presets lists the three presets with their
   change lists; Preview on Researcher shows the real diff
   (defaultMode chat -> research, web_search off -> on);
3. Apply via the UI: the Applied badge shows, settings / features /
   the preset prompt / the Research Analyst agent all take effect;
4. Agent Hub shows the applied preset name where agent defaults are
   displayed;
5. Undo via the UI: settings, flags, prompt and agent are restored
   exactly, and the applied preset clears.

Run:
    .venv-linux/bin/python -u tests/e2e/probe_p3_45_setup_presets.py
Screenshots + backend logs land in test-results/p3-45-probe/ (internal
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
import urllib.parse
import urllib.request
from contextlib import suppress
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from cryptography.fernet import Fernet
from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
ARTIFACTS = ROOT / "test-results" / "p3-45-probe"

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


def _api(backend_url, path, data=None, token=None, method=None):
    req = urllib.request.Request(
        backend_url + path,
        data=json.dumps(data).encode() if data is not None else None,
        headers={
            "Content-Type": "application/json",
            **({"Authorization": f"Bearer {token}"} if token else {}),
        },
        method=method,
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


def main() -> int:
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="sangam-p345-") as temporary:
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
    page.locator("#authUsername").fill("p345probe")
    page.locator("#authPassword").fill("Probe-Test-Password-123")
    page.locator("#authSubmit").click()
    expect(page.locator("#authOverlay")).to_have_class(re.compile("hidden"), timeout=30000)
    expect(page.locator("#messageInput")).to_be_visible(timeout=30000)


def _open_settings_section(page, section):
    page.evaluate(
        "async (s) => { const {showToolSection} = await import('/js/features/tabs/tabs.js');"
        " showToolSection('settings', s); }",
        section,
    )
    expect(page.locator("[data-setup-presets-body]")).to_be_visible(timeout=30000)


def _probe(frontend_url, backend_url, backend) -> int:
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            context = browser.new_context(
                viewport={"width": 1280, "height": 900}, service_workers="block"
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
                {"username": "p345probe", "password": "Probe-Test-Password-123"},
            )
            assert status in (200, 201), f"register failed: {status}"
            page.goto(frontend_url, wait_until="domcontentloaded", timeout=60000)
            _ensure_logged_in(page, frontend_url)

            # ============ Check 1: Setup presets section lists all three ====
            print("CHECK 1: Settings -> Setup presets lists Researcher/Coder/Writer")
            _open_settings_section(page, "setup-presets")
            cards = page.locator("[data-setup-preset]")
            expect(cards).to_have_count(3, timeout=30000)
            for name in ("researcher", "coder", "writer"):
                expect(page.locator(f"[data-setup-preset='{name}']")).to_be_visible()
            researcher = page.locator("[data-setup-preset='researcher']")
            expect(researcher).to_contain_text("Research Analyst")
            expect(researcher).to_contain_text("Researcher — default prompt")
            expect(researcher).to_contain_text("web_search")
            print("PASS check 1: three presets with change lists")

            # ============ Check 2: Preview shows the real diff ====
            print("CHECK 2: Preview Researcher shows the live diff")
            researcher.locator("[data-preview='researcher']").click()
            region = researcher.locator("[data-preview-region]")
            expect(region).to_contain_text("would apply", timeout=15000)
            expect(region).to_contain_text("defaultMode")
            expect(region).to_contain_text("research")
            expect(region.locator("[data-apply='researcher']")).to_be_visible()
            print("PASS check 2: preview diff visible with Apply")

            # ============ Check 3: Apply via UI takes effect ====
            print("CHECK 3: Apply Researcher via UI")
            region.locator("[data-apply='researcher']").click()
            expect(
                page.locator("[data-setup-preset='researcher'] [data-applied-badge]")
            ).to_be_visible(timeout=30000)
            settings = api_get(page, "/user/settings")["settings"]
            assert settings["defaultMode"] == "research", settings
            assert settings["webSearchMaxResults"] == 10, settings
            features = api_get(page, "/features")["features"]
            assert features["web_search"] is True, features
            prompts = api_get(page, "/prompts")["prompts"]
            assert any(p["title"] == "Researcher — default prompt" for p in prompts), prompts
            agents = api_get(page, "/agents")
            assert any(a["name"] == "Research Analyst" for a in agents), agents
            assert api_get(page, "/presets")["applied_preset"] == "researcher"
            print("PASS check 3: settings, flags, prompt and agent all applied")

            # ============ Check 4: Agent Hub shows the applied preset ====
            print("CHECK 4: Agent Hub shows the applied setup preset name")
            page.evaluate(
                "async () => { const {openToolTab} = await import('/js/features/tabs/tabs.js');"
                " openToolTab('work.agents'); }"
            )
            note = page.locator("#hubSetupPresetNote")
            expect(note).to_be_visible(timeout=30000)
            expect(note).to_contain_text("Researcher")
            print("PASS check 4: hub note shows Researcher")

            # ============ Check 5: Undo via UI restores state ====
            print("CHECK 5: Undo Researcher via UI restores state")
            _open_settings_section(page, "setup-presets")
            page.locator("[data-setup-preset='researcher'] [data-undo='researcher']").click()
            expect(
                page.locator("[data-setup-preset='researcher'] [data-applied-badge]")
            ).to_be_hidden(timeout=30000)
            settings = api_get(page, "/user/settings")["settings"]
            assert settings.get("defaultMode") in (None, "chat"), settings
            features = api_get(page, "/features")
            assert features["overrides"] == {}, features
            prompts = api_get(page, "/prompts")["prompts"]
            assert prompts == [], prompts
            agents = api_get(page, "/agents")
            assert agents == [], agents
            assert api_get(page, "/presets")["applied_preset"] is None
            print("PASS check 5: undo restored settings, flags, prompt and agent")

            assert not page_errors, f"page errors: {page_errors}"
            print("ALL 5 CHECKS PASSED, 0 page errors")
            return 0
        finally:
            browser.close()


if __name__ == "__main__":
    raise SystemExit(main())
