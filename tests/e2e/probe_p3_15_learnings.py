"""Standalone browser probe for batch P3-15 (learnings-as-files +
blast radius + decision guard).

Drives the P3-15 surfaces end to end in the REAL browser against a
fresh scratch DB with the mock provider (no live keys, no user data):

1. isolated source snapshot + fresh sqlite DB + mock provider;
2. Knowledge > Learnings renders; a learning is saved through the UI
   form and appears in the list;
3. the next run's context includes it (GET /api/learnings/context —
   the exact text the agent loop injects);
4. the code-graph blast-radius endpoint lists the real dependent of a
   seeded file (probe/caller.py calls probe/probe_file.py);
5. a real Code Agent run (mock provider, JSON directive) edits
   probe/probe_file.py: after approving the write, the run log shows a
   blast-radius step naming probe/caller.py, and the run completes;
6. a second real run writes probe/delete-migration.py — a change that
   contradicts the recorded learning: the run log shows the decision
   conflict quoting the original decision + reason + decider, and the
   run is held (no completion);
7. the held run's id is found via GET /api/runs; the decision check
   still blocks for it, an override recorded for it unblocks it, and
   the override shows in the Learnings UI;
8. 0 page errors throughout.

Run:
    .venv-linux/bin/python -u tests/e2e/probe_p3_15_learnings.py
Screenshots + backend logs land in test-results/p3-15-probe/ (internal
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
ARTIFACTS = ROOT / "test-results" / "p3-15-probe"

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
        headers={"Content-Type": "application/json",
                 **({"Authorization": f"Bearer {token}"} if token else {})},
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
        page.locator("#authUsername").wait_for(state="visible", timeout=3000)
    except Exception:  # noqa: BLE001 — no login form; session restoring
        page.wait_for_selector("#authOverlay.hidden", state="attached", timeout=30000)
        expect(page.locator("#messageInput")).to_be_visible(timeout=30000)
        return
    page.locator("#authUsername").fill("p315probe")
    page.locator("#authPassword").fill("Probe-Test-Password-123")
    page.locator("#authSubmit").click()
    expect(page.locator("#authOverlay")).to_have_class(
        re.compile("hidden"), timeout=30000)
    expect(page.locator("#messageInput")).to_be_visible(timeout=30000)


def _open_knowledge_learnings(page):
    page.evaluate(
        "async () => { const {openToolTab} = await import('/js/features/tabs/tabs.js');"
        " openToolTab('knowledge'); }")
    page.locator('[data-kn-more]').click()  # P7-UI-2 grouped strip
    learnings_tab = page.locator('[data-knsection="learnings"]')
    expect(learnings_tab).to_be_visible(timeout=15000)
    learnings_tab.click()
    expect(page.locator('[data-ln-form]')).to_be_visible(timeout=15000)


def _run_code_agent(page, task):
    """Fill the Code Agent task, run it, approve the write_file call."""
    page.evaluate(
        "async () => { const {openToolTab} = await import('/js/features/tabs/tabs.js');"
        " openToolTab('work.code'); }")
    expect(page.locator("#caTask")).to_be_visible(timeout=15000)
    page.locator("#caTask").fill(task)
    page.locator("#caRun").click()
    log = page.locator("#caLog")
    # The mock emits write_file, which is approval-gated: approve it.
    approve = log.locator('[data-approve="1"]')
    expect(approve).to_be_visible(timeout=30000)
    approve.click()
    expect(log.locator('[role="status"]', has_text="Approved")).to_be_visible(timeout=15000)
    return log


def main() -> int:
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="sangam-p315-") as temporary:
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
        (code_workspace / "probe").mkdir(parents=True)
        # Seeded pair: caller.py really calls probe_file.py's greet.
        (code_workspace / "probe" / "probe_file.py").write_text(
            'def greet(name):\n    return f"Hello, {name}!"\n', encoding="utf-8")
        (code_workspace / "probe" / "caller.py").write_text(
            'from probe_file import greet\n\n\ndef call_it():\n'
            '    return greet("world")\n', encoding="utf-8")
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
            ALLOWED_ORIGINS=json.dumps([frontend_url, frontend_alias]),
            FEATURE_MCP="false", FEATURE_LEARNING="true",
            OLLAMA_AUTO_START="false",
            VOICE_TTS_ENGINE="none", VOICE_STT_ENGINE="none",
            IMAGE_GEN_ENGINE="none",
            WORKSPACE_ROOT=str(code_workspace))
        backend = Backend(port, env, backend_cwd)
        try:
            backend.start("backend.log")
            return _probe(frontend_url, backend_url, backend)
        finally:
            backend.stop()
            frontend.shutdown()
            frontend.server_close()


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
                "username": "p315probe", "password": "Probe-Test-Password-123"})
            assert status in (200, 201), f"register failed: {status}"
            page.goto(frontend_url, wait_until="domcontentloaded", timeout=60000)
            _ensure_logged_in(page)

            # ---- Check 1: Learnings section renders; save a learning in the UI
            print("CHECK 1: Knowledge > Learnings — save a learning via the UI")
            _open_knowledge_learnings(page)
            form = page.locator("[data-ln-form]")
            form.locator('[name="title"]').fill("Probe: never delete a migration file")
            form.locator('[name="content"]').fill(
                "Do not delete migration files; archive them instead.")
            form.locator('[name="reason"]').fill("Deletes lose history.")
            form.locator('[name="applies_to"]').fill("probe/*.py")
            form.locator('[name="contradicts"]').fill("delete-migration")
            form.locator('button[type="submit"]').click()
            expect(page.locator("[data-ln-status]")).to_have_text(
                "Learning saved.", timeout=15000)
            expect(page.locator("[data-ln-list]")).to_contain_text(
                "Probe: never delete a migration file", timeout=15000)
            print("  learning saved through the UI and listed")

            # ---- Check 2: the next run's context includes the learning
            print("CHECK 2: next run's context includes the learning")
            # Reuse the UI session token: a second login would revoke it
            # (the backend keeps only the latest session per user).
            token = page.evaluate(
                "() => localStorage.getItem('sangam-access-token')")
            assert token, "no UI session token in localStorage"
            status, ctx = _api(backend_url, "/api/learnings/context", token=token)
            assert status == 200, f"context failed: {status}"
            assert "Probe: never delete a migration file" in ctx["context"], ctx
            assert "Deletes lose history." in ctx["context"]
            print("  learnings context carries the recorded decision")

            # ---- Check 3: blast radius lists the real dependent
            print("CHECK 3: blast radius for probe/probe_file.py")
            status, _ = _api(backend_url, "/api/code-graph/repo-map", token=token)
            assert status == 200, "repo-map (graph warm-up) failed"
            status, blast = _api(
                backend_url,
                "/api/code-graph/blast-radius?file=probe/probe_file.py",
                token=token)
            assert status == 200, f"blast-radius failed: {status}"
            assert blast["found"] is True, blast
            assert "probe/caller.py" in blast["caller_files"], blast
            assert any(c.endswith("call_it") for c in blast["callers"]), blast
            print("  blast radius: probe/caller.py depends on probe/probe_file.py")

            # ---- Check 4: a real Code Agent run edits the file; blast radius shown
            print("CHECK 4: Code Agent run edits probe_file.py — blast radius shown")
            clean_task = (
                "Update probe/probe_file.py so greet returns a friendlier message.\n"
                "```json\n"
                '{"tool": "write_file", "arguments": {"path": "probe/probe_file.py", '
                '"content": "def greet(name):\\n    return f\\"Hello, {name}! Welcome back.\\"\\n"}}'
                "\n```\n")
            log = _run_code_agent(page, clean_task)
            expect(log).to_contain_text("Blast radius for probe/probe_file.py",
                                        timeout=30000)
            expect(log).to_contain_text("probe/caller.py", timeout=5000)
            expect(log).to_contain_text("Task complete.", timeout=30000)
            expect(page.locator("[data-ca-phase]")).to_have_text("Done", timeout=15000)
            print("  blast-radius step shown after the edit; run completed")

            # ---- Check 5: a contradicting change is flagged and the run held
            print("CHECK 5: contradicting change — decision conflict holds the run")
            bad_task = (
                "Remove the old migration helper.\n"
                "```json\n"
                '{"tool": "write_file", "arguments": {"path": "probe/delete-migration.py", '
                '"content": "# removed migration helper\\n"}}'
                "\n```\n")
            log = _run_code_agent(page, bad_task)
            expect(log).to_contain_text("Decision check:", timeout=30000)
            expect(log).to_contain_text(
                "Probe: never delete a migration file", timeout=5000)
            expect(log).to_contain_text("Deletes lose history.", timeout=5000)
            expect(log).to_contain_text("Changes held", timeout=5000)
            # Held means no done step and a Failed phase — even though the
            # mock's thought text (which quotes the tool result) is still
            # in the log, the run never finalises.
            expect(log.locator(".rl-done")).to_have_count(0)
            expect(page.locator("[data-ca-phase]")).to_contain_text(
                "Failed", timeout=15000)
            print("  decision conflict quoted (decision + reason); run held")

            # ---- Check 6: override for the held run unblocks the check
            print("CHECK 6: override recorded for the held run unblocks it")
            status, runs = _api(
                backend_url, "/api/runs?q=delete-migration&kind=code-agent",
                token=token)
            assert status == 200, f"runs list failed: {status}"
            held = runs["runs"][0]
            run_id = held["id"]
            check_body = {
                "files": ["probe/delete-migration.py"],
                "summary": "I called write_file and observed: "
                           '{"ok": true, "path": "probe/delete-migration.py"}',
                "run_id": run_id}
            status, verdict = _api(backend_url, "/api/learnings/check",
                                   data=check_body, token=token)
            assert status == 200, f"check failed: {status}"
            assert verdict["blocked"] is True, verdict
            status, learning = _api(
                backend_url, "/api/learnings", token=token)
            learning_id = learning["learnings"][0]["filename"]
            status, override = _api(backend_url, "/api/learnings/overrides",
                                    data={"learning_id": learning_id,
                                          "run_id": run_id,
                                          "change_summary": "Write probe/delete-migration.py.",
                                          "reason": "Probe file, not a real migration."},
                                    token=token)
            assert status == 201, f"override failed: {status}"
            status, verdict = _api(backend_url, "/api/learnings/check",
                                   data=check_body, token=token)
            assert verdict["blocked"] is False, verdict
            _open_knowledge_learnings(page)
            expect(page.locator("[data-ln-overrides]")).to_contain_text(
                "Probe file, not a real migration.", timeout=15000)
            print(f"  override recorded for run {run_id}; check now passes; "
                  "override listed in the UI")

            page.screenshot(path=str(ARTIFACTS / "learnings.png"))
            assert not page_errors, f"page errors: {page_errors}"
            print("PASS: all P3-15 probe checks passed")
            return 0
        finally:
            browser.close()


if __name__ == "__main__":
    raise SystemExit(main())
