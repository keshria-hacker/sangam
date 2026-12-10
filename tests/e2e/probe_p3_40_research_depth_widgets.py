"""Standalone browser probe for batch P3-40 (research depth dial +
domain-scoped search + answer widgets).

Drives the P3-40 surfaces end to end in the REAL browser against a
fresh scratch DB with the mock provider (no live keys, no user data):

1. isolated source snapshot + fresh sqlite DB + mock provider;
2. open the Research workspace: the depth dial (Speed / Balanced /
   Deep) is visible with its mapping hint; pick Deep, scope the run
   to example.com, submit — the created job (via the API) has
   depth_mode deep, breadth 6, depth 3, domains ["example.com"];
   selecting the job in the UI shows "Depth: Deep" and
   "Search limited to: example.com";
3. switch the dial to Speed and submit again — the second created
   job has breadth 2 / depth 1, i.e. switching the dial changes the
   run (the live web search may fail in this sandbox; the probe
   asserts on the created jobs, not on search results);
4. back in Chat, send "What is 6*7?" — the calculation widget
   renders inline in the reply showing 6*7 = 42 (local evaluation,
   no model call);
5. 0 page errors throughout, no traceback in the backend log.

Run:
    .venv-linux/bin/python -u tests/e2e/probe_p3_40_research_depth_widgets.py
Screenshots + backend logs land in test-results/p3-40-probe/ (internal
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
ARTIFACTS = ROOT / "test-results" / "p3-40-probe"

BOOT = """
import faulthandler; faulthandler.enable()
import uvicorn; uvicorn.run('backend.main:app', host='127.0.0.1', port={port})
"""


def _api(backend_url, path, data=None, *, token=None, csrf=None,
         method=None, cookies=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if csrf:
        headers["X-CSRF-Token"] = csrf
    if cookies:
        headers["Cookie"] = cookies
    req = urllib.request.Request(
        backend_url + path,
        data=json.dumps(data).encode() if data is not None else None,
        headers=headers,
        method=method or ("POST" if data is not None else "GET"),
    )
    # A plain opener (no cookie jar): the browser owns the session
    # after login, and its cookies are passed explicitly via
    # ``cookies`` — a jar here would silently send the stale
    # pre-login session cookie and trip the CSRF check.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=30) as resp:
            return resp.status, json.loads(resp.read() or b"{}")
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read() or b"{}")


def _browser_cookies(context) -> str:
    """The browser context's cookies as one Cookie header value."""
    return "; ".join(f"{c['name']}={c['value']}" for c in context.cookies())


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
    with tempfile.TemporaryDirectory(prefix="sangam-p340-") as temporary:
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
        code_workspace.mkdir(parents=True)
        backend_cwd = snapshot / "backend-cwd"
        backend_cwd.mkdir()
        env = {k: v for k, v in os.environ.items() if k.upper() in {
            "PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "USERPROFILE",
            "APPDATA", "LOCALAPPDATA", "HOME"}}
        env.update(
            TEST_MODE="1", SANGAM_MOCK_PROVIDER="1", PYTHONUNBUFFERED="1",
            PYTHONPATH=str(snapshot / "mainfiles"),
            MASTER_KEY=Fernet.generate_key().decode(),
            DATABASE_URL=f"sqlite+aiosqlite:///{snapshot}/probe.db",
            CHROMA_DB_PATH=str(snapshot / "chroma"),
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


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *_args):
        pass

    def copyfile(self, source, outputfile):
        with suppress(BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
            super().copyfile(source, outputfile)


def _ensure_logged_in(page, frontend_url):
    try:
        page.locator("#authUsername").wait_for(state="visible", timeout=3000)
    except Exception:  # noqa: BLE001 — no login form; session restoring
        page.wait_for_selector("#authOverlay.hidden", state="attached", timeout=30000)
        expect(page.locator("#messageInput")).to_be_visible(timeout=30000)
        return
    page.locator("#authUsername").fill("p340probe")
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


def _jobs(backend_url, token, csrf, cookies):
    status, body = _api(backend_url, "/api/research/jobs",
                        token=token, csrf=csrf, cookies=cookies)
    assert status == 200, f"list jobs failed: {status} {body}"
    # The list rows carry id/question/status only — fetch each
    # job's full record for the depth + scope fields.
    jobs = []
    for row in body.get("jobs", []):
        status, detail = _api(backend_url, f"/api/research/jobs/{row['id']}",
                              token=token, csrf=csrf, cookies=cookies)
        assert status == 200, f"get job failed: {status} {detail}"
        jobs.append(detail)
    return jobs


def _wait_for_jobs(backend_url, token, csrf, cookies, count, timeout=90):  # noqa: PLR0917 — probe helper mirrors the P3-38 _api signature (url + auth trio + count)
    deadline = time.monotonic() + timeout
    jobs = []
    while time.monotonic() < deadline:
        jobs = _jobs(backend_url, token, csrf, cookies)
        if len(jobs) >= count:
            return jobs
        time.sleep(1)
    raise AssertionError(f"only {len(jobs)} research job(s) after {timeout}s")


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
            status, auth = _api(backend_url, "/api/auth/register", {
                "username": "p340probe", "password": "Probe-Test-Password-123"})
            assert status in (200, 201), f"register failed: {status}"
            page.goto(frontend_url, wait_until="domcontentloaded", timeout=60000)
            _ensure_logged_in(page, frontend_url)
            # The browser now holds the live session: read its token
            # from localStorage instead of signing in again via the
            # API — a second sign-in would delete the browser's
            # session ("keep only the latest") and the Hub's own
            # fetches would 401.
            token = page.evaluate(
                "() => localStorage.getItem('sangam-access-token')")
            assert token, "browser login left no access token"
            csrf = next((c["value"] for c in context.cookies()
                         if c["name"] == "sangam_csrf"), None)
            assert csrf, "browser login left no CSRF cookie"
            cookies = _browser_cookies(context)

            # ---- Check 1: depth dial visible; Deep + domain scope ----
            print("CHECK 1: depth dial visible, Deep run scoped to example.com")
            _open_tab(page, "knowledge.research", "[data-depth-fieldset]")
            fieldset = page.locator("[data-depth-fieldset]")
            expect(fieldset).to_be_visible(timeout=15000)
            for value in ("speed", "balanced", "deep"):
                expect(fieldset.locator(f"input[value='{value}']")).to_have_count(1)
            expect(page.locator("[data-depth-hint]")).to_contain_text("Speed: 2 questions")
            expect(page.locator("[data-depth-hint]")).to_contain_text("Deep: 6 questions")
            fieldset.locator("input[value='deep']").check()
            page.locator("[data-domains]").fill("example.com")
            form = page.locator("form[data-research-form]")
            question = form.locator("textarea").first
            question.fill("What did the Mars rover find?")
            run = form.locator("button[type='submit']")
            expect(run).to_be_enabled(timeout=30000)
            run.click()
            jobs = _wait_for_jobs(backend_url, token, csrf, cookies, 1)
            deep_job = jobs[0]
            assert deep_job["depth_mode"] == "deep", deep_job
            assert (deep_job["breadth"], deep_job["depth"]) == (6, 3), deep_job
            assert deep_job["domains"] == ["example.com"], deep_job
            print(f"  deep job {deep_job['id']}: breadth 6, depth 3, domains example.com")
            # The run itself may take a while (live search) or fail
            # in this sandbox — wait for the form to settle, then the
            # job is selectable from Recent research and its display
            # shows the dial + scope.
            expect(form).not_to_have_attribute("data-workspace-pending-action", "", timeout=180000)
            jobs_select = page.locator("[data-jobs]")
            expect(jobs_select).to_be_enabled(timeout=15000)
            jobs_select.select_option(deep_job["id"])
            expect(page.locator("[data-research-depth]")).to_contain_text("Deep", timeout=15000)
            expect(page.locator("[data-research-depth]")).to_contain_text("6 questions")
            expect(page.locator("[data-research-scope]")).to_contain_text(
                "Search limited to: example.com", timeout=15000)
            print("  UI shows Depth: Deep + Search limited to: example.com")

            # ---- Check 2: switching the dial to Speed changes the run ----
            print("CHECK 2: switch dial to Speed, second job is breadth 2 / depth 1")
            fieldset.locator("input[value='speed']").check()
            page.locator("[data-domains]").fill("")
            question.fill("What did the Mars rover find?")
            expect(run).to_be_enabled(timeout=30000)
            run.click()
            jobs = _wait_for_jobs(backend_url, token, csrf, cookies, 2)
            speed_job = next(j for j in jobs if j["id"] != deep_job["id"])
            assert speed_job["depth_mode"] == "speed", speed_job
            assert (speed_job["breadth"], speed_job["depth"]) == (2, 1), speed_job
            assert speed_job["domains"] == [], speed_job
            print(f"  speed job {speed_job['id']}: breadth 2, depth 1, all web")
            expect(form).not_to_have_attribute("data-workspace-pending-action", "", timeout=180000)

            # ---- Check 3: calculation widget renders inline in chat ----
            print("CHECK 3: 'What is 6*7?' renders a calculation card in chat")
            page.goto(frontend_url, wait_until="domcontentloaded", timeout=60000)
            expect(page.locator("#messageInput")).to_be_visible(timeout=30000)
            # Readiness (verify_app_smoke): Send stays enabled in the
            # static HTML before initChatEvents runs, and a click
            # before then does nothing — wait for the model button
            # and a filled token counter, which prove init ran.
            expect(page.locator("#sendBtn")).to_be_enabled(timeout=30000)
            expect(page.locator("#modelSelectorBtn")).to_contain_text("Mock (smoke test)", timeout=30000)
            expect(page.locator("#tokenCounter")).not_to_be_empty(timeout=30000)
            page.locator("#messageInput").fill("What is 6*7?")
            page.locator("#sendBtn").click()
            widget = page.locator(".chat-answer-widget")
            expect(widget).to_be_visible(timeout=60000)
            expect(widget).to_contain_text("6*7")
            expect(widget).to_contain_text("42")
            print("  calculation widget visible: 6*7 = 42")

            page.screenshot(path=str(ARTIFACTS / "research-depth-widgets.png"))
            assert not page_errors, f"page errors: {page_errors}"
            log = (ARTIFACTS / "backend.log").read_text(encoding="utf-8")
            assert "Traceback" not in log, "backend log contains a traceback"
            print("PASS: all P3-40 probe checks passed")
            return 0
        finally:
            browser.close()


if __name__ == "__main__":
    raise SystemExit(main())
