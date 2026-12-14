"""Standalone browser probe for batch P3-13 (agent persona templates + team rosters).

Drives the P3-13 surfaces end to end in the REAL browser against a fresh
scratch DB with the mock provider (no live keys, no user data):

1. isolated source snapshot + fresh sqlite DB + mock provider;
2. Agent Hub: the Templates section lists the 20 curated templates;
   instantiating one creates the agent (visible under My agents), and a
   second instantiate is idempotent (no duplicate);
3. Teams tab: instantiating the Startup MVP team template creates its
   5 member agents;
4. Roster flow: Export fills the roster box; pasting a fresh roster,
   Preview shows what would be created, Import is disabled until the
   preview and then creates the agents; importing the same roster again
   creates nothing new.

Run:
    .venv-linux/bin/python -u tests/e2e/probe_p3_13_agent_templates.py
Screenshots + backend logs land in test-results/p3-13-probe/ (internal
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
ARTIFACTS = ROOT / "test-results" / "p3-13-probe"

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
        headers={"Content-Type": "application/json",
                 **({"Authorization": f"Bearer {token}"} if token else {})},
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
    with tempfile.TemporaryDirectory(prefix="sangam-p313-") as temporary:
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
    page.locator("#authUsername").fill("p313probe")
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


def _agent_names(page):
    return {a["name"] for a in api_get(page, "/agents")}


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
                "username": "p313probe", "password": "Probe-Test-Password-123"})
            assert status in (200, 201), f"register failed: {status}"
            page.goto(frontend_url, wait_until="domcontentloaded", timeout=60000)
            _ensure_logged_in(page, frontend_url)

            # ============ Check 1: templates listed in the Agent Hub ====
            print("CHECK 1: Agent Hub lists the 20 curated templates")
            _open_tab(page, "work.agents", "#hubTemplates")
            expect(page.locator("#hubTemplates [data-template-slug]")).to_have_count(
                20, timeout=30000)
            slugs = page.locator("#hubTemplates [data-template-slug]").evaluate_all(
                "els => els.map(e => e.dataset.templateSlug)")
            assert "security-reviewer" in slugs and "test-engineer" in slugs, slugs
            divisions = {"engineering", "testing", "security", "research"}
            assert len(api_get(page, "/agent-templates?division=security")) == 5
            print(f"  templates: {len(slugs)} across divisions {sorted(divisions)}")
            print("PASS check 1: 20 templates listed")

            # ============ Check 2: instantiate one template ============
            print("CHECK 2: instantiate Test Engineer -> agent appears, no duplicate")
            card = page.locator("[data-template-slug='test-engineer']")
            card.locator("[data-template-instantiate]").click()
            expect(page.locator("#hubMine")).to_contain_text(
                "Test Engineer", timeout=30000)
            assert "Test Engineer" in _agent_names(page)
            card.locator("[data-template-instantiate]").click()
            page.wait_for_timeout(2000)
            assert list(_agent_names(page)).count("Test Engineer") == 1
            assert len(_agent_names(page)) == 1, _agent_names(page)
            print("PASS check 2: instantiated once, second instantiate idempotent")

            # ============ Check 3: team template instantiate ==========
            print("CHECK 3: Teams tab — instantiate Startup MVP (5 members)")
            page.locator("button[data-agentsub='teams']").click()
            expect(page.locator("#teamTemplates [data-team-template-slug]")).to_have_count(
                4, timeout=30000)
            team_card = page.locator("[data-team-template-slug='startup-mvp']")
            team_card.locator("[data-team-template-instantiate]").click()
            for _ in range(30):
                if len(_agent_names(page)) >= 5:
                    break
                time.sleep(1)
            names = _agent_names(page)
            assert {"Backend Engineer", "Frontend Engineer", "Test Engineer",
                    "Product Researcher", "Technical Writer"} <= names, names
            assert len(names) == 5, names  # 5 members, Test Engineer shared
            print(f"  agents after team instantiate: {sorted(names)}")
            print("PASS check 3: Startup MVP created its 5 members (1 shared)")

            # ============ Check 4: export -> dry-run -> import ========
            print("CHECK 4: roster export, dry-run preview, import")
            page.locator("#teamRosterExport").click()
            expect(page.locator("#teamRosterInput")).not_to_have_value("", timeout=30000)
            exported = json.loads(page.locator("#teamRosterInput").input_value())
            assert exported["format"] == "sangam-team-roster"
            assert len(exported["agents"]) == 5, exported
            # Fresh roster: two templates not yet instantiated.
            fresh = {"format": "sangam-team-roster", "version": 1,
                     "name": "Security pair",
                     "agents": [{"slug": "security-reviewer", "name": "Security Reviewer"},
                                {"slug": "threat-modeller", "name": "Threat Modeller"}]}
            page.locator("#teamRosterInput").fill(json.dumps(fresh))
            # Import is disabled until the preview runs.
            assert page.locator("#teamRosterImport").is_disabled()
            page.locator("#teamRosterDryRun").click()
            expect(page.locator("#teamRosterPreview")).to_contain_text(
                "Would create: Security Reviewer, Threat Modeller", timeout=30000)
            expect(page.locator("#teamRosterImport")).to_be_enabled(timeout=5000)
            page.locator("#teamRosterImport").click()
            for _ in range(30):
                if "Security Reviewer" in _agent_names(page):
                    break
                time.sleep(1)
            names = _agent_names(page)
            assert {"Security Reviewer", "Threat Modeller"} <= names, names
            assert len(names) == 7, names
            # Re-import the same roster: dry-run says already exists, import
            # creates nothing new.
            page.locator("#teamRosterInput").fill(json.dumps(fresh))
            page.locator("#teamRosterDryRun").click()
            expect(page.locator("#teamRosterPreview")).to_contain_text(
                "Already exists: Security Reviewer, Threat Modeller", timeout=30000)
            page.locator("#teamRosterImport").click()
            page.wait_for_timeout(2000)
            assert len(_agent_names(page)) == 7, _agent_names(page)
            print("PASS check 4: export -> preview -> import -> re-import idempotent")

            page.screenshot(path=str(ARTIFACTS / "teams-rosters.png"))
            assert not page_errors, f"page errors: {page_errors}"
            print(f"ALL CHECKS PASSED, 0 page errors, {len(_agent_names(page))} agents")
            return 0
        finally:
            browser.close()


if __name__ == "__main__":
    raise SystemExit(main())
