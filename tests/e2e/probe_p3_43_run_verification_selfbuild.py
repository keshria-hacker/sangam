"""Standalone browser probe for batch P3-43 (independent post-run
verification + self-build rule).

Drives the P3-43 layer end to end in the REAL browser against a
fresh scratch DB with the mock provider (no live keys, no user data,
no live network):

1. isolated source snapshot + fresh sqlite DB + mock provider;
2. independent verification: a run seeded with a write/edit
   tool_result diff that deletes a test — clicking "Verify run" in
   its run detail records a FAIL verdict naming the deleted test,
   visible in the detail; a second run with a clean diff verifies
   as PASS;
3. self-build rule: the same correction recorded twice proposes
   exactly one trial helper — visible in Knowledge > Learnings
   with Apply + Undo, nothing applied until Apply; Undo withdraws
   it; a second correction (saved-prompt kind) applied through the
   UI creates the prompt, and Undo removes it again;
4. 0 page errors.

Run:
    .venv-linux/bin/python -u tests/e2e/probe_p3_43_run_verification_selfbuild.py
Screenshots + backend logs land in test-results/p3-43-probe/ (internal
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
ARTIFACTS = ROOT / "test-results" / "p3-43-probe"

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

DELETED_TEST_DIFF = """--- a/tests/test_greet.py
+++ b/tests/test_greet.py
@@ -1,8 +1,5 @@
 import greet
 
 
-def test_greet_names_user():
-    assert greet.greet("Ada") == "Hello, Ada"
-
-
 def test_greet_empty():
     assert greet.greet("") == "Hello"
"""

CLEAN_DIFF = """--- a/mainfiles/backend/greet.py
+++ b/mainfiles/backend/greet.py
@@ -1,4 +1,5 @@
 import os
 
 
 def greet(name):
+    # Say hello by name.
     return f"Hello, {name}"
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
    with opener.open(req, timeout=60) as resp:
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


def main() -> int:
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="sangam-p343-") as temporary:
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
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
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
            DATABASE_URL=f"sqlite+aiosqlite:///{snapshot}/probe.sqlite3",
            ALLOWED_ORIGINS=json.dumps([frontend_url, frontend_alias]),
            FEATURE_MCP="false", FEATURE_LEARNING="true",
            FEATURE_ANALYTICS="true",
            OLLAMA_AUTO_START="false",
            VOICE_TTS_ENGINE="none", VOICE_STT_ENGINE="none",
            IMAGE_GEN_ENGINE="auto",
            SANGAM_LEARNINGS_DIR=str(snapshot / "learnings"),
            SANGAM_SELFBUILD_PATH=str(snapshot / "selfbuild.json"),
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
    page.locator("#authUsername").fill("p343probe")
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


def _open_run_detail(page, run_id):
    _open_tab(page, "work.activity", "#runHistory")
    page.locator("#runsRefresh").click()
    details_el = page.locator(f"[data-run-detail='{run_id}']")
    expect(details_el).to_be_visible(timeout=30000)
    details_el.locator("summary").click()
    body = details_el.locator("[data-run-detail-body]")
    expect(body).to_be_visible(timeout=30000)
    return body


def api_get(page, path):
    return page.evaluate(
        "async (p) => { const {apiGet} = await import('/js/shared/http.js');"
        " return await (await apiGet(p)).json(); }", path)


def api_post(page, path, data):
    return page.evaluate(
        "async ([p, d]) => { const {apiPost} = await import('/js/shared/http.js');"
        " return await (await apiPost(p, d)).json(); }", [path, data])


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
            status, reg = _api(backend_url, "/api/auth/register", {
                "username": "p343probe", "password": "Probe-Test-Password-123"})
            assert status in (200, 201), f"register failed: {status}"
            # NOTE: the register token is NOT reused below — the UI
            # login creates a fresh session and revokes it, so all
            # seeding goes through the page's authenticated fetch.
            page.goto(frontend_url, wait_until="domcontentloaded", timeout=60000)
            _ensure_logged_in(page, frontend_url)

            # ---- Check 1: deleted-test diff verifies FAIL, verdict visible ----
            print("CHECK 1: run whose diff deletes a test verifies FAIL")
            seeded = api_post(page, "/runs", {
                "kind": "code-agent", "title": "Remove a flaky test",
                "model": "mock::smoke-test", "status": "done", "steps": [
                    {"kind": "tool_call", "tool": "edit_file",
                     "content": 'edit_file({"path": "tests/test_greet.py"})',
                     "tool_args": {"path": "tests/test_greet.py"}},
                    {"kind": "tool_result", "tool": "edit_file",
                     "content": json.dumps(
                         {"ok": True, "path": "tests/test_greet.py",
                          "diff": DELETED_TEST_DIFF})},
                    {"kind": "done", "content": "All tests pass."},
                ]})
            fail_id = seeded["id"]
            print(f"  seeded run: {fail_id}")
            body = _open_run_detail(page, fail_id)
            verify_btn = body.locator("[data-run-verify]")
            expect(verify_btn).to_be_visible(timeout=30000)
            verify_btn.click()
            # The detail reloads after verification; poll the API for
            # the recorded verdict, then assert the re-rendered text.
            deadline = time.monotonic() + 30
            verdict = None
            while time.monotonic() < deadline:
                verdict = api_get(page, f"/runs/{fail_id}").get(
                    "verification_verdict") or {}
                if verdict.get("verdict"):
                    break
                time.sleep(0.5)
            assert verdict.get("verdict") == "fail", f"verdict: {verdict}"
            assert any(f.get("rule") == "deleted-test"
                       and "test_greet_names_user" in f.get("detail", "")
                       for f in verdict.get("findings", [])), verdict
            assert verdict.get("diff_source") == "recorded-steps", verdict
            detail_body = page.locator(
                f"[data-run-detail='{fail_id}'] [data-run-detail-body]")
            expect(detail_body).to_contain_text(
                "Run verification: fail", timeout=30000)
            expect(detail_body).to_contain_text("test_greet_names_user")
            print("  FAIL verdict recorded from the recorded diff, visible "
                  "in the run detail")
            page.screenshot(path=str(ARTIFACTS / "verify-fail.png"))

            # ---- Check 2: clean diff verifies PASS ----
            print("CHECK 2: clean diff verifies PASS")
            seeded2 = api_post(page, "/runs", {
                "kind": "code-agent", "title": "Add a comment",
                "model": "mock::smoke-test", "status": "done", "steps": [
                    {"kind": "done", "content": "Done."}]})
            clean_id = seeded2["id"]
            result = api_post(page, f"/runs/{clean_id}/verify",
                              {"diff": CLEAN_DIFF, "check_ci": False})
            assert result.get("verdict") == "pass", result
            assert result.get("findings") == []
            body2 = _open_run_detail(page, clean_id)
            expect(body2).to_contain_text("Run verification: pass",
                                          timeout=30000)
            print("  PASS verdict visible in the run detail")
            page.screenshot(path=str(ARTIFACTS / "verify-pass.png"))

            # ---- Check 3: repeated correction proposes a trial helper ----
            print("CHECK 3: same correction twice proposes one trial helper")
            text = "Always use tabs for Python"
            first = api_post(page, "/selfbuild/corrections", {"text": text})
            assert first.get("occurrences") == 1
            assert first.get("proposal") is None
            second = api_post(page, "/selfbuild/corrections",
                              {"text": "always use tabs for python!"})
            assert second.get("occurrences") == 2
            proposal = second.get("proposal") or {}
            assert proposal.get("status") == "trial", proposal
            assert proposal.get("kind") == "memory_note", proposal
            helper_id = proposal["id"]
            # Trial-only: nothing in the learnings store yet.
            learnings = api_get(page, "/learnings").get("learnings", [])
            assert not any("Always use tabs" in (item.get("title") or "")
                           for item in learnings), learnings
            _open_tab(page, "knowledge", "[data-knsection=\"learnings\"]")
            page.locator("[data-knsection=\"learnings\"]").click()
            helper_card = page.locator(f"[data-helper-id='{helper_id}']")
            expect(helper_card).to_be_visible(timeout=30000)
            expect(helper_card).to_contain_text("Remember: Always use tabs")
            expect(helper_card).to_contain_text("trial")
            expect(helper_card.locator("[data-helper-apply]")).to_be_visible()
            expect(helper_card.locator("[data-helper-undo]")).to_be_visible()
            print("  trial helper visible in Knowledge > Learnings with "
                  "Apply + Undo; nothing applied yet")
            page.screenshot(path=str(ARTIFACTS / "trial-helper.png"))
            # One-click undo withdraws the trial helper.
            helper_card.locator("[data-helper-undo]").click()
            deadline = time.monotonic() + 30
            while time.monotonic() < deadline:
                helpers = api_get(page, "/selfbuild/helpers").get("helpers", [])
                if any(h.get("id") == helper_id
                       and h.get("status") == "undone" for h in helpers):
                    break
                time.sleep(0.5)
            helpers = api_get(page, "/selfbuild/helpers").get("helpers", [])
            assert any(h.get("id") == helper_id
                       and h.get("status") == "undone" for h in helpers), helpers
            expect(page.locator("body")).to_contain_text(
                "No trial helpers", timeout=30000)
            print("  Undo withdrew the trial helper; list is empty again")

            # ---- Check 4: apply through the UI creates the prompt; undo removes it ----
            print("CHECK 4: saved-prompt helper applies and undoes via the UI")
            prompt_text = "Start every reply with 'Summary:'"
            api_post(page, "/selfbuild/corrections", {"text": prompt_text})
            proposed = api_post(page, "/selfbuild/corrections",
                                {"text": prompt_text})
            prompt_helper = (proposed.get("proposal") or {})
            assert prompt_helper.get("kind") == "saved_prompt", prompt_helper
            prompt_id = prompt_helper["id"]
            _open_tab(page, "knowledge", "[data-knsection=\"learnings\"]")
            page.locator("[data-knsection=\"learnings\"]").click()
            prompt_card = page.locator(f"[data-helper-id='{prompt_id}']")
            expect(prompt_card).to_be_visible(timeout=30000)
            prompt_card.locator("[data-helper-apply]").click()
            deadline = time.monotonic() + 30
            created = []
            while time.monotonic() < deadline:
                created = api_get(page, "/prompts").get("prompts", [])
                if any(p.get("category") == "selfbuild" for p in created):
                    break
                time.sleep(0.5)
            assert any(p.get("category") == "selfbuild" for p in created), created
            print("  Apply created the saved prompt")
            page.screenshot(path=str(ARTIFACTS / "helper-applied.png"))
            prompt_card.locator("[data-helper-undo]").click()
            deadline = time.monotonic() + 30
            while time.monotonic() < deadline:
                remaining = api_get(page, "/prompts").get("prompts", [])
                if not any(p.get("category") == "selfbuild"
                           for p in remaining):
                    break
                time.sleep(0.5)
            remaining = api_get(page, "/prompts").get("prompts", [])
            assert not any(p.get("category") == "selfbuild"
                           for p in remaining), remaining
            print("  Undo removed the applied prompt")

            assert not page_errors, f"page errors: {page_errors}"
            print("PASS: all P3-43 probe checks passed")
            return 0
        finally:
            browser.close()


if __name__ == "__main__":
    raise SystemExit(main())
