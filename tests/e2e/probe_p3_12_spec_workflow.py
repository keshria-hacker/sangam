"""Standalone browser probe for batch P3-12 (spec-driven workflow).

Drives the P3-12 surfaces end to end in the REAL browser against a
fresh scratch DB with the mock provider (no live keys, no user data):

1. isolated source snapshot + fresh sqlite DB + mock provider;
2. register + log in through the real UI;
3. create a project (API, via the page's own http client), open Work >
   Engineering through the command palette, and create a spec through
   the Spec workflow form (title / problem / principles / goals /
   constraints / plan / tasks) — the server advances constitution ->
   spec -> clarify -> plan -> tasks and publishes four versioned
   'spec' artifacts into the project;
4. the spec card lists all four stage artifacts; "Run convergence
   check" runs the loop against the tasks' real `true` check commands
   and the report says "Status: converged";
5. the bug flow through the UI (record bug -> fix attempt with a real
   test command -> verify "verified") and the idea flow (intake ->
   research -> define -> shape -> decide "go");
6. Work > Artifacts lists the published spec artifacts (type filter
   "Specs" finds them);
7. 0 page errors throughout.

Run:
    .venv-linux/bin/python -u tests/e2e/probe_p3_12_spec_workflow.py
Screenshots + backend logs land in test-results/p3-12-probe/ (internal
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
ARTIFACTS = ROOT / "test-results" / "p3-12-probe"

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
    page.locator("#authUsername").fill("p312probe")
    page.locator("#authPassword").fill("Probe-Test-Password-123")
    page.locator("#authSubmit").click()
    expect(page.locator("#authOverlay")).to_have_class(re.compile("hidden"), timeout=30000)
    expect(page.locator("#messageInput")).to_be_visible(timeout=30000)


def api_call(page, method, path, body=None):
    return page.evaluate(
        """async ({method, path, body}) => {
             const {apiGet, apiPost} = await import('/js/shared/http.js');
             const res = method === 'GET' ? await apiGet(path)
               : await apiPost(path, body ?? {});
             return await res.json();
           }""",
        {"method": method, "path": path, "body": body},
    )


def open_palette_option(page, query, option_name):
    # Playwright's keyboard.press("Control+p") is swallowed by the
    # browser (Ctrl+P is a trusted-key browser shortcut), so the
    # palette is opened by dispatching the same keydown the app's own
    # listener handles — the real shortcut path, not a direct call.
    # Retry: palette init is a dynamic import at app boot and its
    # listener may attach after the chat UI is already visible.
    for _ in range(30):
        opened = page.evaluate(
            "() => { const ov = document.querySelector('#paletteOverlay');"
            " if (ov && !ov.classList.contains('hidden')) return true;"
            " document.dispatchEvent(new KeyboardEvent('keydown',"
            " {key: 'p', ctrlKey: true, bubbles: true, cancelable: true}));"
            " return false; }")
        if opened:
            break
        page.wait_for_timeout(1000)
    search = page.get_by_role("combobox", name="Command search")
    expect(search).to_be_visible(timeout=15000)
    search.fill(query)
    option = page.get_by_role("option", name=option_name)
    expect(option).to_be_visible(timeout=30000)
    option.click()


def main() -> int:
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="sangam-p312-") as temporary:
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
            DATABASE_URL=f"sqlite+aiosqlite:///{snapshot / 'p312-probe.db'}",
            ALLOWED_ORIGINS=json.dumps([frontend_url, frontend_alias]),
            FEATURE_MCP="false",
            FEATURE_LEARNING="true",
            OLLAMA_AUTO_START="false",
            VOICE_TTS_ENGINE="none",
            VOICE_STT_ENGINE="none",
            IMAGE_GEN_ENGINE="none",
            WORKSPACE_ROOT=str(code_workspace),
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
                {"username": "p312probe", "password": "Probe-Test-Password-123"},
            )
            assert status in (200, 201), f"register failed: {status}"
            page.goto(frontend_url, wait_until="domcontentloaded", timeout=60000)
            _ensure_logged_in(page)

            # ---- Check 1: project + Engineering page render
            print("CHECK 1: create a project, open Work > Engineering")
            project = api_call(page, "POST", "/projects", {"name": "Probe spec project"})
            project_id = project["id"]
            assert project_id, f"project create: {project}"
            open_palette_option(page, "Engineering", "Engineering")
            expect(page.locator("#specTitle")).to_be_visible(timeout=30000)
            # P7-UI-1: New spec collapses below the spec list.
            page.locator("[data-spec-create] > summary").click()
            expect(page.locator("#specTitleInput")).to_be_visible(timeout=5000)
            print("  Engineering page renders with the Spec workflow section")

            # ---- Check 2: create a spec through the form
            print("CHECK 2: create spec (constitution -> spec -> plan -> tasks)")
            page.locator("#specProjectSelect").select_option(project_id)
            page.locator("#specTitleInput").fill("Probe login")
            page.locator("#specProblemInput").fill("Users need to log in and export.")
            page.locator("#specPrinciplesInput").fill(
                "Principle: tests before code\nPrinciple: no silent failures")
            page.locator("#specGoalsInput").fill(
                "Log in with email and password\nExport data as CSV")
            page.locator("#specConstraintsInput").fill("No new tables")
            page.locator("#specPlanResearch").fill(
                "Login via the existing session scheme; export as CSV.")
            page.locator("#specPlanModel").fill("User(id, email); Export(id, user_id)")
            page.locator("#specPlanContracts").fill("POST /api/export -> CSV download")
            page.locator("#specPlanQuickstart").fill("1. Register 2. Log in 3. Export")
            page.locator("#specTasksInput").fill(
                "Implement login — files: src/auth.py — covers: FR-001 — check: true\n"
                "Implement export — files: src/export.py — covers: FR-002, FR-003 — check: true")
            page.locator("#specCreateForm button[type=submit]").click()
            spec_card = page.locator("#specList .lib-card", has_text="Spec: Probe login")
            expect(spec_card).to_be_visible(timeout=30000)
            expect(spec_card).to_contain_text("Spec: Probe login — constitution", timeout=5000)
            expect(spec_card).to_contain_text("Spec: Probe login — spec", timeout=5000)
            expect(spec_card).to_contain_text("Spec: Probe login — plan", timeout=5000)
            expect(spec_card).to_contain_text("Spec: Probe login — tasks", timeout=5000)
            expect(spec_card).to_contain_text("tasks", timeout=5000)
            print("  spec created; card lists all four stage artifacts")
            page.screenshot(path=str(ARTIFACTS / "spec-created.png"))

            # ---- Check 3: convergence loop says Converged
            print("CHECK 3: convergence loop (real `true` check commands)")
            spec_card.locator("[data-converge]").click()
            report = spec_card.locator("[data-converge-report]")
            expect(report).to_contain_text("Status: converged", timeout=60000)
            expect(report).to_contain_text("Uncovered FRs: none", timeout=5000)
            expect(report).to_contain_text("Failing tasks: none", timeout=5000)
            print("  convergence report: converged")
            page.screenshot(path=str(ARTIFACTS / "spec-converged.png"))

            # ---- Check 4: bug flow through the UI
            print("CHECK 4: bug flow (assess -> fix -> verify)")
            pipe_id = api_call(page, "GET", f"/projects/{project_id}/specs")[0]["pipeline_id"]
            page.locator("#specBugPipe").select_option(pipe_id)
            page.locator("#specBugTitle").fill("Probe crash on save")
            page.locator("#specBugSymptoms").fill("500 on save")
            page.locator("#specBugRepro").fill("Click save twice")
            page.locator("#specBugForm button[type=submit]").click()
            bug_row = page.locator("#specBugList .lib-card", has_text="Probe crash on save")
            expect(bug_row).to_be_visible(timeout=30000)
            expect(bug_row).to_contain_text("assessed", timeout=5000)
            bug_id = api_call(
                page, "GET", f"/engineering/{pipe_id}/chain/bugs")[0]["id"]
            page.locator("#specBugFixSelect").select_option(bug_id)
            page.locator("#specBugFixCmd").fill("true")
            page.locator("#specBugFixForm button[type=submit]").click()
            expect(bug_row).to_contain_text("fix-attempted", timeout=30000)
            page.locator("#specBugVerifySelect").select_option(bug_id)
            page.locator("#specBugVerdict").select_option("verified")
            page.locator("#specBugEvidence").fill("Green in the probe run")
            page.locator("#specBugVerifyForm button[type=submit]").click()
            expect(bug_row).to_contain_text("verified", timeout=30000)
            print("  bug assessed -> fix-attempted -> verified")

            # ---- Check 5: idea flow through the UI
            print("CHECK 5: idea flow (intake -> research -> define -> shape -> decide)")
            page.locator("#specIdeaPipe").select_option(pipe_id)
            page.locator("#specIdeaTitle").fill("Probe dark mode")
            page.locator("#specIdeaProblem").fill("Too bright at night")
            page.locator("#specIdeaForm button[type=submit]").click()
            idea_row = page.locator("#specIdeaList .lib-card", has_text="Probe dark mode")
            expect(idea_row).to_be_visible(timeout=30000)
            idea_id = api_call(
                page, "GET", f"/engineering/{pipe_id}/chain/ideas")[0]["id"]
            for stage in ("research", "define", "shape"):
                page.locator("#specIdeaSelect").select_option(idea_id)
                page.locator("#specIdeaStage").select_option(stage)
                page.locator("#specIdeaArtifact").fill(f"{stage} notes from the probe")
                page.locator("#specIdeaAdvanceForm button[type=submit]").click()
                expect(idea_row).to_contain_text(stage, timeout=30000)
            page.locator("#specIdeaSelect").select_option(idea_id)
            page.locator("#specIdeaStage").select_option("decide")
            page.locator("#specIdeaDecision").select_option("go")
            page.locator("#specIdeaRationale").fill("Cheap to build; users asked")
            page.locator("#specIdeaAdvanceForm button[type=submit]").click()
            expect(idea_row).to_contain_text("go", timeout=30000)
            print("  idea decided: go")

            # ---- Check 6: published spec artifacts listed under Work > Artifacts
            print("CHECK 6: Work > Artifacts lists the spec artifacts")
            open_palette_option(page, "Artifacts", "Artifacts")
            search = page.locator(".artifact-filters input[name=query]")
            expect(search).to_be_visible(timeout=30000)
            search.fill("Probe login")
            page.locator(".artifact-filters select[name=type]").select_option("spec")
            page.locator(".artifact-filters button[type=submit]").click()
            panel = page.locator("[data-artifact-panel]")
            expect(panel).to_contain_text("Spec: Probe login — spec", timeout=30000)
            print("  spec artifacts listed (type filter: Specs)")

            assert not page_errors, f"page errors: {page_errors}"
            print(f"PROBE PASS: 0 page errors; {len(page_errors)} recorded")
            return 0
        finally:
            browser.close()


if __name__ == "__main__":
    raise SystemExit(main())
