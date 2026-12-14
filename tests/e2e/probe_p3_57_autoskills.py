"""Standalone browser probe for batch P3-57 (stack detection -> skill
suggestion/install + audited-registry security model).

Drives the P3-57 surfaces end to end in the REAL browser against a
fresh scratch DB with the mock provider (no live keys, no user data):

1. POST /api/skills/stack-suggest on a seeded workspace
   (package.json react+typescript+tailwind, pyproject fastapi)
   detects the stack, suggests ONLY real registry skills (no
   frontend-design / react-typescript-patterns / django-patterns
   phantoms), and carries a dry-run preview per suggestion;
2. POST /api/skills/registry-audit records the SHA-256 manifest +
   ingest audits; GET reports every skill ok;
3. a tampered pack skill file reports mismatch, and one-click
   install of a skill from that pack is REFUSED (409) with a visible
   error — never silently installed; restoring the file lets the
   install land and the skill load;
4. the Library Skills tab: Detect stack shows the suggestions, an
   Install click lands a skill from a disabled pack, and the skill
   cards show the audit state;
5. 0 page errors throughout.

Run:
    .venv-linux/bin/python -u tests/e2e/probe_p3_57_autoskills.py
Screenshots + backend logs land in test-results/p3-57-probe/ (internal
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
ARTIFACTS = ROOT / "test-results" / "p3-57-probe"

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
        method=method or ("POST" if data is not None else "GET"),
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=30) as resp:
            return resp.status, json.loads(resp.read() or b"{}")
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read() or b"{}")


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
    page.locator("#authUsername").fill("p357probe")
    page.locator("#authPassword").fill("Probe-Test-Password-123")
    page.locator("#authSubmit").click()
    expect(page.locator("#authOverlay")).to_have_class(re.compile("hidden"), timeout=30000)
    expect(page.locator("#messageInput")).to_be_visible(timeout=30000)


def _open_library_skills(page):
    page.evaluate(
        "async () => { const {openToolTab} = await import('/js/features/tabs/tabs.js');"
        " openToolTab('library.skills'); }"
    )
    expect(page.locator("#libStackDetectBtn")).to_be_visible(timeout=15000)


def main() -> int:
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="sangam-p357-") as temporary:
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
        # Seeded workspace: a known stack (React + TS + Tailwind on the
        # frontend, FastAPI on the backend).
        code_workspace = snapshot / "code-workspace"
        code_workspace.mkdir(parents=True)
        (code_workspace / "package.json").write_text(
            json.dumps({"dependencies": {"react": "^18", "typescript": "^5", "tailwindcss": "^3"}}),
            encoding="utf-8",
        )
        (code_workspace / "pyproject.toml").write_text(
            '[project]\nname = "probe"\ndependencies = ["fastapi"]\n', encoding="utf-8"
        )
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
            OLLAMA_AUTO_START="false",
            VOICE_TTS_ENGINE="none",
            VOICE_STT_ENGINE="none",
            IMAGE_GEN_ENGINE="none",
            WORKSPACE_ROOT=str(code_workspace),
        )
        backend = Backend(port, env, backend_cwd)
        try:
            backend.start("backend.log")
            return _probe(frontend_url, backend_url, backend, snapshot)
        finally:
            backend.stop()
            frontend.shutdown()
            frontend.server_close()


def _probe(frontend_url, backend_url, backend, snapshot) -> int:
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
                {"username": "p357probe", "password": "Probe-Test-Password-123"},
            )
            assert status in (200, 201), f"register failed: {status}"
            page.goto(frontend_url, wait_until="domcontentloaded", timeout=60000)
            _ensure_logged_in(page)
            token = page.evaluate("() => localStorage.getItem('sangam-access-token')")
            assert token, "no UI session token in localStorage"

            # ---- Check 1: stack-suggest detects + suggests real skills only
            print("CHECK 1: POST /api/skills/stack-suggest on the seeded stack")
            status, suggest = _api(backend_url, "/api/skills/stack-suggest", {}, token=token)
            assert status == 200, f"stack-suggest failed: {status} {suggest}"
            stack = suggest["detected_stack"]
            for tech in ("python", "fastapi", "react", "typescript", "tailwind"):
                assert tech in stack, stack
            names = {s["name"] for s in suggest["suggestions"]}
            assert "api-design" in names, names
            assert not names & {
                "frontend-design",
                "react-typescript-patterns",
                "django-patterns",
            }, names
            assert "tailwind" in suggest["unmapped_stack"], suggest
            for s in suggest["suggestions"]:
                assert s["dry_run"]["detail"], s
            print(f"  stack {stack}; suggestions {sorted(names)}; phantoms absent; dry-run present")

            # ---- Check 2: registry audit refresh records manifest; all ok
            print("CHECK 2: POST /api/skills/registry-audit records the manifest")
            status, refreshed = _api(backend_url, "/api/skills/registry-audit", {}, token=token)
            assert status == 200, f"registry-audit refresh failed: {status}"
            assert refreshed["totals"]["ok"] == refreshed["totals"]["total"] > 0
            assert refreshed["totals"]["mismatch"] == 0
            status, summary = _api(backend_url, "/api/skills/registry-audit", token=token)
            assert status == 200 and summary["manifest"] is not None
            print(f"  manifest recorded: {refreshed['totals']['total']} skills, all ok")

            # ---- Check 3: tampered pack skill -> mismatch + install refused
            print("CHECK 3: tampered skill is refused, never silently installed")
            tdd_md = (
                snapshot
                / "mainfiles"
                / "backend"
                / "skills"
                / "packs"
                / "engineering"
                / "skills"
                / "tdd"
                / "SKILL.md"
            )
            original = tdd_md.read_bytes()
            try:
                tdd_md.write_bytes(original + b"\nTampered for P3-57 probe.\n")
                status, summary = _api(backend_url, "/api/skills/registry-audit", token=token)
                rows = {r["skill"]: r["status"] for r in summary["verification"]}
                assert rows.get("tdd") == "mismatch", rows
                status, refused = _api(
                    backend_url, "/api/skills/stack-install", {"skill": "tdd"}, token=token
                )
                assert status == 409, f"tampered install not refused: {status} {refused}"
                assert "hash verification" in json.dumps(refused), refused
                print("  tdd mismatch reported; stack-install refused with 409")
            finally:
                tdd_md.write_bytes(original)
                assert tdd_md.read_bytes() == original
            status, installed = _api(
                backend_url, "/api/skills/stack-install", {"skill": "tdd"}, token=token
            )
            assert status == 200, f"restored install failed: {status} {installed}"
            assert installed["pack"] == "engineering"
            status, detail = _api(backend_url, "/api/skills/tdd", token=token)
            assert status == 200, f"tdd not loaded after install: {status}"
            print("  restored file installs; tdd loads via GET /api/skills/tdd")

            # ---- Check 4: Library Skills tab — detect, install, audit shown
            print("CHECK 4: Library Skills tab — Detect stack + one-click install")
            _open_library_skills(page)
            page.locator("#libStackDetectBtn").click()
            result = page.locator("#libStackResult")
            expect(result).to_contain_text("Detected stack:", timeout=15000)
            expect(result).to_contain_text("api-design", timeout=5000)
            expect(result).not_to_contain_text("frontend-design", timeout=5000)
            expect(result).to_contain_text("No registry skill for: tailwind", timeout=5000)
            # data-analysis lives in the still-disabled science-essentials
            # pack: one click installs it via pack enable.
            install_btn = result.locator('[data-stack-install="data-analysis"]')
            expect(install_btn).to_be_visible(timeout=5000)
            install_btn.click()
            expect(result.locator('[data-stack-install-status="data-analysis"]')).to_contain_text(
                "Installed via pack science-essentials", timeout=15000
            )
            status, detail = _api(backend_url, "/api/skills/data-analysis", token=token)
            assert status == 200, f"data-analysis not loaded: {status}"
            # The unified list reloaded after the install: a loaded
            # config skill shows its ingest-audit state on its card.
            skill_list = page.locator("#libSkillList")
            expect(skill_list).to_contain_text("Audit: clean", timeout=15000)
            print(
                "  suggestions render; data-analysis installed via the UI; "
                "audit state visible on skill cards"
            )

            page.screenshot(path=str(ARTIFACTS / "stack-suggest.png"))
            assert not page_errors, f"page errors: {page_errors}"
            print("PASS: all P3-57 probe checks passed")
            return 0
        finally:
            browser.close()


if __name__ == "__main__":
    raise SystemExit(main())
