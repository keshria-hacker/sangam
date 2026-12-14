"""Standalone browser probe for batch P3-17 (post-run judge + secret
redaction + ultrafast mode).

Drives the P3-17 surfaces end to end in the REAL browser (real Node
Playwright driver, real Chromium) against a fresh scratch DB with the
mock provider (no live keys, no user data):

1. isolated source snapshot + fresh sqlite DB + mock provider;
2. a local fixture page (login form) served on 127.0.0.1;
3. a selector-mode browser run via the API (review first, then run
   with the review_id) that types a secret — assert: the run
   completes, the review shows `<secret:probe-password>` (never the
   value), the response + audit rows + judge endpoint carry the
   secret ONLY as the marker, and the judge verdict is present
   (unavailable with the mock provider — its canned prose is not a
   parseable verdict — with the deterministic flags);
4. an ultrafast-mode browser run against the same fixture — assert:
   `a11y_snapshot` returns a real accessibility tree (button/textbox
   roles), and a11y-addressed type + click fill the form and submit
   it (extracted welcome text proves the actions really ran);
5. the Security page (Work > Security) renders the judge block for
   the run ("Judge unavailable" + description) and the secret value
   appears nowhere in the rendered page;
6. 0 page errors throughout.

Honest limits, stated here and in batches/P3-17.md: the mock
provider returns canned prose, never a JSON verdict, so the probe
proves the judge UI + unavailable state + deterministic flags with
the mock provider; the model-verdict path (a parsed verdict stored
and served) is proven by tests/test_p3_17_browser_judge.py with an
injected completer. A live model was not available in this
environment.

Run:
    .venv-linux/bin/python -u tests/e2e/probe_p3_17_browser_judge.py
Screenshots + backend logs land in test-results/p3-17-probe/ (internal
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
ARTIFACTS = ROOT / "test-results" / "p3-17-probe"

# The planted secret: must appear ONLY as <secret:probe-password>
# in every trace, audit row, API response and rendered page.
PROBE_SECRET = "P3-17-Probe-Secret-987"
SECRET_NAME = "probe-password"

LOGIN_HTML = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>Example form</title></head>
<body>
<h1>Sign in</h1>
<form id="loginForm">
<label>Username <input id="username" name="username" type="text"></label>
<label>Password <input id="password" name="password" type="password"></label>
<button id="go" type="submit">Sign in</button>
</form>
<div id="welcome" aria-live="polite"></div>
<script>
document.getElementById('loginForm').addEventListener('submit', function (e) {
  e.preventDefault();
  var name = document.getElementById('username').value || 'guest';
  document.getElementById('welcome').textContent = 'Welcome, ' + name;
});
</script>
</body></html>
"""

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


def _api(backend_url, path, data=None, token=None, csrf=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if csrf:
        headers["X-CSRF-Token"] = csrf
    req = urllib.request.Request(
        backend_url + path,
        data=json.dumps(data).encode() if data is not None else None,
        headers=headers,
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(req, timeout=60) as resp:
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


def _ensure_logged_in(page):
    try:
        page.locator("#authUsername").wait_for(state="visible", timeout=10000)
    except Exception:  # noqa: BLE001 — no login form; session restoring
        page.wait_for_selector("#authOverlay.hidden", state="attached", timeout=30000)
        expect(page.locator("#messageInput")).to_be_visible(timeout=30000)
        return
    page.locator("#authUsername").fill("p317probe")
    page.locator("#authPassword").fill("Probe-Test-Password-123")
    page.locator("#authSubmit").click()
    expect(page.locator("#authOverlay")).to_have_class(
        re.compile("hidden"), timeout=30000)
    expect(page.locator("#messageInput")).to_be_visible(timeout=30000)


def _find_node_modules():
    """playwright-core for the real Node driver. The driver resolves
    it by walking up from its own path, so the snapshot needs a
    node_modules dir at its root. The worktree has none; the main
    checkout does."""
    candidates = [
        Path.home() / "workspace" / "sangam" / "node_modules",
        ROOT / "node_modules",
    ]
    for candidate in candidates:
        if (candidate / "playwright-core").is_dir():
            return candidate
    return None


def main() -> int:
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    node_modules = _find_node_modules()
    if node_modules is None:
        print("FAIL: no node_modules/playwright-core found — the real "
              "driver cannot run from a snapshot")
        return 1
    with tempfile.TemporaryDirectory(prefix="sangam-p317-") as temporary:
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
        # The real driver imports playwright-core by walking up from
        # its own path; point the snapshot root at the real tree's
        # node_modules (read-only symlink, nothing is installed).
        (snapshot / "node_modules").symlink_to(
            node_modules, target_is_directory=True)
        # Local fixture pages (login form) on 127.0.0.1.
        fixture_dir = snapshot / "fixture"
        fixture_dir.mkdir()
        (fixture_dir / "form.html").write_text(LOGIN_HTML, encoding="utf-8")
        fixture = ThreadingHTTPServer(
            ("127.0.0.1", 0),
            functools.partial(QuietHandler, directory=str(fixture_dir)))
        threading.Thread(target=fixture.serve_forever, daemon=True).start()
        fixture_port = fixture.server_port
        fixture_base = f"http://127.0.0.1:{fixture_port}"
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
            DATABASE_URL=f"sqlite+aiosqlite:///{snapshot}/backend.db",
            ALLOWED_ORIGINS=json.dumps([frontend_url, frontend_alias]),
            FEATURE_MCP="false", FEATURE_LEARNING="true",
            OLLAMA_AUTO_START="false",
            VOICE_TTS_ENGINE="none", VOICE_STT_ENGINE="none",
            IMAGE_GEN_ENGINE="none",
            WORKSPACE_ROOT=str(code_workspace))
        backend = Backend(port, env, backend_cwd)
        try:
            backend.start("backend.log")
            return _probe(frontend_url, backend_url, backend, fixture_base,
                          fixture_port)
        finally:
            backend.stop()
            fixture.shutdown()
            fixture.server_close()
            frontend.shutdown()
            frontend.server_close()


def _probe(frontend_url, backend_url, backend, fixture_base, fixture_port) -> int:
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
                "username": "p317probe", "password": "Probe-Test-Password-123"})
            assert status in (200, 201), f"register failed: {status}"
            page.goto(frontend_url, wait_until="domcontentloaded", timeout=60000)
            _ensure_logged_in(page)
            # The UI login above creates a fresh session (and drops
            # the earlier one), so the API token must be taken AFTER
            # it — the P3-14 probe does the same.
            status, login = _api(backend_url, "/api/auth/login", {
                "username": "p317probe",
                "password": "Probe-Test-Password-123"})
            assert status == 200, f"login failed: {status}"
            token = login["access_token"]
            csrf = login["csrf_token"]

            # ---- Setup: allowlist the fixture host:port, create + approve a run
            print("SETUP: allowlist fixture + create/approve run")
            status, _ = _api(backend_url, "/api/security/allowlist",
                             {"host_pattern": f"127.0.0.1:{fixture_port}"},
                             token=token, csrf=csrf)
            assert status == 201, f"allowlist failed: {status}"
            status, run = _api(backend_url, "/api/security/runs",
                               {"target": f"{fixture_base}/form.html",
                                "tool_class": "browser-automation",
                                "browser_automation_approved": True},
                               token=token, csrf=csrf)
            assert status == 201, f"create run failed: {status}"
            run_id = run["id"]
            status, _ = _api(backend_url, f"/api/security/runs/{run_id}/approve",
                             {}, token=token, csrf=csrf)
            assert status == 200, f"approve failed: {status}"
            print(f"  run {run_id} approved")

            # ---- Check 1: selector-mode run typing a secret (real driver)
            print("CHECK 1: selector-mode browser run types a secret")
            actions = [
                {"action": "navigate", "url": f"{fixture_base}/form.html"},
                {"action": "type", "selector": "#username", "text": "ada"},
                {"action": "type", "selector": "#password",
                 "text": PROBE_SECRET, "secret": SECRET_NAME},
                {"action": "screenshot", "name": "after-login"},
                {"action": "submit", "selector": "#go", "purpose": "form"},
                {"action": "extract", "selector": "#welcome"},
            ]
            status, review = _api(
                backend_url, f"/api/security/runs/{run_id}/browser/review",
                {"mode": "automation", "actions": actions}, token=token, csrf=csrf)
            assert status == 200, f"review failed: {status}"
            fills = {f["selector"]: f for f in review["fills"]}
            assert fills["#password"]["value"] == f"<secret:{SECRET_NAME}>", review
            assert fills["#password"]["redacted"] is True
            assert PROBE_SECRET not in json.dumps(review), "secret in review response"
            print("  review shows <secret:probe-password>, never the value")
            status, result = _api(
                backend_url, f"/api/security/runs/{run_id}/browser",
                {"mode": "automation", "actions": actions,
                 "review_id": review["review_id"]}, token=token, csrf=csrf)
            assert status == 200, f"browser run failed: {status}"
            assert PROBE_SECRET not in json.dumps(result), "secret in run response"
            ran = result["results"]
            assert all(r.get("ok") for r in ran), ran
            assert [r["action"] for r in ran] == [
                "navigate", "type", "type", "screenshot", "submit", "extract"], ran
            typed = [r for r in ran if r["action"] == "type" and r.get("secret")]
            assert typed == [{"action": "type", "ok": True,
                              "selector": "#password",
                              "secret": f"<secret:{SECRET_NAME}>"}], ran
            assert result["results"][-1].get("text") == "Welcome, ada", ran
            assert result["screenshot_paths"], "no screenshot recorded"
            print("  real driver ran all 6 actions; form submitted (Welcome, ada); "
                  "secret recorded only as the marker")
            # The judge ran: unavailable with the mock provider (canned
            # prose is not a parseable verdict), deterministic flags clean.
            judge = result["judge"]
            assert judge is not None, "no judge in the response"
            assert judge["available"] is False, judge
            assert judge["success"] is None, judge
            assert judge["model"] == "mock::smoke-test", judge
            assert judge["model_error"] == "unparseable reply", judge
            assert judge["prompt_injection_detected"] is False, judge
            assert judge["bot_block_or_captcha_detected"] is False, judge
            print("  judge present: unavailable (mock provider), no invented verdict")

            # ---- Check 2: audit rows + judge endpoint carry no secret
            print("CHECK 2: audit rows + judge endpoint carry no secret")
            status, audit = _api(
                backend_url, f"/api/security/runs/{run_id}/audit", token=token, csrf=csrf)
            assert status == 200, f"audit failed: {status}"
            assert PROBE_SECRET not in json.dumps(audit), "secret in audit rows"
            judged = [a for a in audit["audit"] if a["action"] == "browser.judged"]
            assert len(judged) == 1, audit
            stored = json.loads(judged[0]["poc_reference"])
            assert stored["available"] is False and stored["success"] is None
            status, got = _api(
                backend_url, f"/api/security/runs/{run_id}/browser/judge",
                token=token, csrf=csrf)
            assert status == 200, f"judge endpoint failed: {status}"
            assert got["judge"]["available"] is False
            assert got["judge"]["success"] is None
            assert PROBE_SECRET not in json.dumps(got), "secret in judge endpoint"
            print("  browser.judged audit row + GET judge endpoint clean")

            # ---- Check 3: ultrafast mode against the same fixture (real driver)
            print("CHECK 3: ultrafast mode — a11y snapshot + role/name actions")
            fast_actions = [
                {"action": "navigate", "url": f"{fixture_base}/form.html"},
                {"action": "a11y_snapshot"},
                {"action": "type",
                 "a11y": {"role": "textbox", "name": "Username"},
                 "text": "ada"},
                {"action": "type",
                 "a11y": {"role": "textbox", "name": "Password"},
                 "text": PROBE_SECRET, "secret": SECRET_NAME},
                {"action": "click",
                 "a11y": {"role": "button", "name": "Sign in"}},
                {"action": "extract", "selector": "#welcome"},
            ]
            status, fast = _api(
                backend_url, f"/api/security/runs/{run_id}/browser",
                {"mode": "automation", "actions": fast_actions,
                 "execution_mode": "ultrafast"}, token=token, csrf=csrf)
            assert status == 200, f"ultrafast run failed: {status}"
            assert PROBE_SECRET not in json.dumps(fast), "secret in ultrafast response"
            assert fast["execution_mode"] == "ultrafast", fast
            fran = fast["results"]
            assert all(r.get("ok") for r in fran), fran
            snap = [r for r in fran if r["action"] == "a11y_snapshot"]
            assert len(snap) == 1, fran
            tree = snap[0].get("tree") or ""
            assert '"role":"button"' in tree, tree[:500]
            assert "Sign in" in tree, tree[:500]
            assert '"role":"textbox"' in tree, tree[:500]
            assert snap[0].get("truncated") is False, snap
            assert fran[-1].get("text") == "Welcome, ada", fran
            print("  a11y snapshot is a real tree (button/textbox roles); "
                  "role+name type + click submitted the form")

            # ---- Check 4: Security page renders the judge block; no secret anywhere
            print("CHECK 4: Security page renders the judge verdict")
            # The API login in SETUP invalidated the UI login's
            # session (only the latest session survives), so the
            # Security page would show "session expired". Reload and
            # log in again in the UI; no API calls follow, so the
            # fresh UI session is the one that matters now.
            page.reload(wait_until="domcontentloaded")
            _ensure_logged_in(page)
            page.evaluate(
                "async (t) => { const {openToolTab} = await import('/js/features/tabs/tabs.js');"
                " openToolTab(t); }", "work.security")
            expect(page.locator("#secRuns")).to_be_visible(timeout=15000)
            judge_block = page.locator(f'[data-judge="{run_id}"]')
            expect(judge_block).to_be_visible(timeout=15000)
            expect(judge_block).to_contain_text("Judge unavailable", timeout=5000)
            expect(judge_block).to_contain_text("mock", timeout=5000)
            body_text = page.locator("body").inner_text()
            assert PROBE_SECRET not in body_text, "secret leaked into the rendered page"
            print("  judge block visible with the unavailable verdict; secret absent")

            page.screenshot(path=str(ARTIFACTS / "security-judge.png"))
            assert not page_errors, f"page errors: {page_errors}"
            print("PASS: all P3-17 probe checks passed")
            return 0
        finally:
            browser.close()


if __name__ == "__main__":
    raise SystemExit(main())
