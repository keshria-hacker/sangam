"""Standalone browser probe for batch P3-54 (grill + glossary +
diagnosing-bugs + handoff, mattpocock/skills adapted).

Drives the P3-54 surfaces end to end in the REAL browser against a
fresh scratch DB with the mock provider (no live keys, no user data):

1. isolated source snapshot + fresh sqlite DB + mock provider;
2. register + log in through the real UI;
3. create a project (API, via the page's own http client), open Work >
   Engineering through the command palette, and start a grill through
   the grill form — the first question is Round 1/10 (goal); answer
   with a term + decision, then answer vaguely with the follow-up box
   ticked and watch the same branch re-asked as a clarification;
   finish the grill and check the status names GLOSSARY.md v1 + ADR
   notes v1, then read the glossary back over the API (term present);
4. open Projects, select the project, edit the glossary in the UI
   (add a term) and save — status says GLOSSARY.md v2, and the API
   reports version 2;
5. back on Engineering, run diagnosing-bugs through the UI on a
   planted bug: an advance with the red box unticked is refused and
   the phase stays reproduce; then reproduce (red) -> minimise ->
   hypothesise -> instrument -> fix -> regression, ending in
   "Diagnosis complete";
6. write a handoff through the UI and check the preview carries the
   pending items; the API's /handoff/latest resume prompt carries
   the same pending items + next step;
7. 0 page errors throughout.

Run:
    .venv-linux/bin/python -u tests/e2e/probe_p3_54_failure_modes.py
Screenshots + backend logs land in test-results/p3-54-probe/ (internal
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
ARTIFACTS = ROOT / "test-results" / "p3-54-probe"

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
    page.locator("#authUsername").fill("p354probe")
    page.locator("#authPassword").fill("Probe-Test-Password-123")
    page.locator("#authSubmit").click()
    expect(page.locator("#authOverlay")).to_have_class(re.compile("hidden"), timeout=30000)
    expect(page.locator("#messageInput")).to_be_visible(timeout=30000)


def api_call(page, method, path, body=None):
    return page.evaluate(
        """async ({method, path, body}) => {
             const {apiGet, apiPost, apiPut} = await import('/js/shared/http.js');
             const res = method === 'GET' ? await apiGet(path)
               : method === 'PUT' ? await apiPut(path, body ?? {})
               : await apiPost(path, body ?? {});
             return await res.json();
           }""",
        {"method": method, "path": path, "body": body},
    )


def open_palette_option(page, query, option_name):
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


def open_tab(page, name):
    """Switch to an open tab by title (the tab strip is the real UI
    path between already-open pages; the palette is exercised in
    Check 1)."""
    tab = page.locator('#tabStrip [role="tab"]', has_text=name)
    expect(tab.first).to_be_visible(timeout=30000)
    tab.first.click()


def main() -> int:
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="sangam-p354-") as temporary:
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
                {"username": "p354probe", "password": "Probe-Test-Password-123"},
            )
            assert status in (200, 201), f"register failed: {status}"
            page.goto(frontend_url, wait_until="domcontentloaded", timeout=60000)
            _ensure_logged_in(page)

            # ---- Check 1: project + Engineering page renders the grill section
            print("CHECK 1: create a project, open Work > Engineering")
            project = api_call(page, "POST", "/projects", {"name": "Probe failure modes"})
            project_id = project["id"]
            assert project_id, f"project create: {project}"
            open_palette_option(page, "Engineering", "Engineering")
            expect(page.locator("#specTitle")).to_be_visible(timeout=30000)
            expect(page.locator("#grillTopicInput")).to_be_visible(timeout=5000)
            expect(page.locator("#diagnoseBugInput")).to_be_visible(timeout=5000)
            expect(page.locator("#handoffGoalInput")).to_be_visible(timeout=5000)
            print("  Engineering page renders with grill / diagnose / handoff sections")

            # ---- Check 2: grill through the UI (question -> answer -> clarification -> finish)
            print("CHECK 2: grill interview (10-round cap, follow-up, artifacts)")
            page.locator("#specProjectSelect").select_option(project_id)
            page.locator("#grillTopicInput").fill("Probe login flow")
            page.locator("#grillForm button[type=submit]").click()
            expect(page.locator("#grillBox")).to_be_visible(timeout=30000)
            expect(page.locator("#grillQuestion")).to_contain_text("Round 1/10", timeout=5000)
            expect(page.locator("#grillQuestion")).to_contain_text("goal", timeout=5000)
            page.locator("#grillAnswerInput").fill("Let users sign in with email.")
            page.locator("#grillTermsInput").fill("Session — A signed-in user context.")
            page.locator("#grillDecisionInput").fill("Email + password only")
            page.locator("#grillAnswerForm button[type=submit]").click()
            expect(page.locator("#grillQuestion")).to_contain_text("Round 2/10", timeout=30000)
            expect(page.locator("#grillQuestion")).to_contain_text("non-goals", timeout=5000)
            # A vague answer with the follow-up box ticked re-asks the
            # same branch as a clarification instead of advancing.
            page.locator("#grillAnswerInput").fill("Something vague.")
            page.locator("#grillFollowUp").check()
            page.locator("#grillAnswerForm button[type=submit]").click()
            expect(page.locator("#grillQuestion")).to_contain_text("Round 3/10", timeout=30000)
            expect(page.locator("#grillQuestion")).to_contain_text("non-goals", timeout=5000)
            expect(page.locator("#grillQuestion")).to_contain_text("clarification", timeout=5000)
            page.locator("#grillFinishButton").click()
            expect(page.locator("#grillStatus")).to_contain_text(
                "GLOSSARY.md v1 + ADR notes v1", timeout=30000)
            glossary = api_call(page, "GET", f"/projects/{project_id}/glossary")
            assert glossary["version"] == 1, f"glossary: {glossary}"
            assert {"term": "Session", "definition": "A signed-in user context."} in glossary["terms"], \
                f"glossary terms: {glossary['terms']}"
            print("  grill asked, clarified, finished; glossary + ADR artifacts written (v1)")
            page.screenshot(path=str(ARTIFACTS / "grill-finished.png"))

            # ---- Check 3: edit the glossary in the Projects UI
            print("CHECK 3: edit the glossary in Projects")
            # First open of Projects goes through the palette (there
            # is no Projects tab yet); later switches use the tab strip.
            open_palette_option(page, "Projects", "Projects")
            # The Projects picker is the select labelled exactly
            # "Project" — the retained Engineering panel also has a
            # project select, so a bare section selector can resolve
            # to the hidden one.
            projects_select = page.get_by_label("Project", exact=True)
            expect(projects_select).to_be_visible(timeout=30000)
            projects_select.select_option(project_id)
            expect(page.locator("[data-project-members]")).to_be_visible(timeout=30000)
            terms_box = page.locator("[data-glossary-terms]")
            expect(terms_box).to_be_visible(timeout=30000)
            expect(terms_box).to_have_value(re.compile("Session"), timeout=30000)
            terms_box.fill("Session — A signed-in user context.\nRun — One agent execution.")
            page.locator("[data-glossary-form] button[type=submit]").click()
            expect(page.locator("[data-glossary-status]")).to_contain_text(
                "Glossary saved (GLOSSARY.md v2)", timeout=30000)
            glossary = api_call(page, "GET", f"/projects/{project_id}/glossary")
            assert glossary["version"] == 2, f"glossary after edit: {glossary}"
            assert len(glossary["terms"]) == 2, f"glossary terms: {glossary['terms']}"
            print("  glossary edited in the UI; now v2 with both terms")

            # ---- Check 4: diagnosing-bugs through the UI (red first)
            print("CHECK 4: diagnosing-bugs (red reproduction -> fix -> regression)")
            open_tab(page, "Engineering")
            expect(page.locator("#grillTopicInput")).to_be_visible(timeout=30000)
            page.locator("#specProjectSelect").select_option(project_id)
            page.locator("#diagnoseBugInput").fill("Probe login 500s on empty password")
            page.locator("#diagnoseForm button[type=submit]").click()
            expect(page.locator("#diagnoseBox")).to_be_visible(timeout=30000)
            expect(page.locator("#diagnoseStatus")).to_contain_text("reproduce", timeout=5000)
            # A reproduce step that never went red is refused: untick
            # the box and the phase stays reproduce.
            page.locator("#diagnoseEvidenceInput").fill("POST /login -> 500")
            page.locator("#diagnosePassedInput").uncheck()
            page.locator("#diagnoseAdvanceForm button[type=submit]").click()
            page.wait_for_timeout(1500)
            expect(page.locator("#diagnoseStatus")).to_contain_text("reproduce", timeout=5000)
            # Now the real red-first loop, all six phases.
            page.locator("#diagnosePassedInput").check()
            page.locator("#diagnoseAdvanceForm button[type=submit]").click()
            expect(page.locator("#diagnoseStatus")).to_contain_text("minimise", timeout=30000)
            for _phase, evidence, next_phase in [
                ("minimise", "empty password field", "hypothesise"),
                ("hypothesise", "missing user lookup on empty password", "instrument"),
                ("instrument", "logged user=None at auth.py:42", "fix"),
                ("fix", "guard None user in auth.py", "regression"),
            ]:
                page.locator("#diagnoseEvidenceInput").fill(evidence)
                page.locator("#diagnoseAdvanceForm button[type=submit]").click()
                expect(page.locator("#diagnoseStatus")).to_contain_text(
                    next_phase, timeout=30000)
            page.locator("#diagnoseEvidenceInput").fill("tests/test_login.py green")
            page.locator("#diagnoseAdvanceForm button[type=submit]").click()
            expect(page.locator("#diagnoseStatus")).to_contain_text(
                "Diagnosis complete", timeout=30000)
            print("  diagnose loop went red, fixed, and regression-passed")
            page.screenshot(path=str(ARTIFACTS / "diagnose-complete.png"))

            # ---- Check 5: handoff through the UI
            print("CHECK 5: handoff doc (done / pending / decisions / next step)")
            page.locator("#handoffGoalInput").fill("Ship probe login")
            page.locator("#handoffDoneInput").fill("Email login works")
            page.locator("#handoffPendingInput").fill("Add SSO\nWrite the migration guide")
            page.locator("#handoffDecisionsInput").fill("Email + password only")
            page.locator("#handoffNextStepInput").fill("Add SSO behind the feature flag.")
            page.locator("#handoffForm button[type=submit]").click()
            expect(page.locator("#handoffStatus")).to_contain_text(
                "Handoff written (v1)", timeout=30000)
            expect(page.locator("#handoffPreview")).to_contain_text("Add SSO", timeout=5000)
            expect(page.locator("#handoffPreview")).to_contain_text(
                "Write the migration guide", timeout=5000)
            latest = api_call(page, "GET", f"/projects/{project_id}/handoff/latest")
            assert latest["parsed"]["pending"] == ["Add SSO", "Write the migration guide"], \
                f"handoff parsed: {latest['parsed']}"
            assert "Add SSO behind the feature flag." in latest["resume_prompt"]
            assert "Write the migration guide" in latest["resume_prompt"]
            print("  handoff written; a fresh run resumes from its pending + next step")

            assert not page_errors, f"page errors: {page_errors}"
            print(f"PROBE PASS: 0 page errors; {len(page_errors)} recorded")
            return 0
        finally:
            browser.close()


if __name__ == "__main__":
    raise SystemExit(main())
