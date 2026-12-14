"""Standalone browser probe for batch P3-29 (automation integrations).

Drives the P3-29 surfaces end to end in the REAL browser against a fresh
scratch DB with the mock provider (no live keys, no user data) and a
local stub HTTP endpoint (no real Slack/GitHub traffic):

1. isolated source snapshot + fresh sqlite DB + mock provider;
2. create a webhook-out integration in the Automations UI pointing at
   the local stub, press Test, and verify the stub receives exactly one
   ``test`` post and the UI attempts section shows it as posted;
3. create a briefing automation (API setup) + an API trigger in the
   Automations UI, Fire now, and verify the stub receives exactly one
   ``run_finished`` post carrying the run id + status ``done`` and no
   message text, and the UI attempts section shows it as posted;
4. create a second webhook-out integration pointing at a closed port,
   fire the trigger again, and verify the run still succeeds (toast
   "Trigger fired") while the failing integration's attempt is recorded
   as failed after exactly 3 tries — in the UI, not just the API.

A failed post never fails the run; a posted result is exactly one
delivery per (integration, run).

Run:
    .venv-linux/bin/python -u tests/e2e/probe_p3_29_automation_integrations.py
Screenshots + backend logs land in test-results/p3-29-probe/ (internal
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
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from cryptography.fernet import Fernet
from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
ARTIFACTS = ROOT / "test-results" / "p3-29-probe"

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


class QuietHandler:
    def log_message(self, *_args):
        pass


class StubHandler(BaseHTTPRequestHandler, QuietHandler):
    """Captures POSTs from the backend's result-posting step."""

    received: list[dict] = []
    lock = threading.Lock()

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b""
        try:
            body = json.loads(raw or b"{}")
        except ValueError:
            body = {"_unparsable": raw.decode("utf-8", "replace")[:500]}
        with self.lock:
            self.received.append({
                "path": self.path,
                "headers": dict(self.headers),
                "json": body,
            })
        payload = json.dumps({"ok": True}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)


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


def wait_until(desc, fn, timeout=60, interval=0.5):
    deadline = time.monotonic() + timeout
    last = None
    while time.monotonic() < deadline:
        try:
            value = fn()
        except Exception as exc:  # noqa: BLE001 — poll until timeout
            last = exc
            value = None
        if value:
            return value
        time.sleep(interval)
    raise AssertionError(f"timed out waiting for: {desc}"
                         + (f" (last error: {last})" if last else ""))


def main() -> int:
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="sangam-p329-") as temporary:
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
        # Local stub endpoint: the backend posts results here (no
        # real Slack/GitHub traffic). A second, closed port is the
        # failing endpoint for check 3.
        stub = ThreadingHTTPServer(("127.0.0.1", 0), StubHandler)
        threading.Thread(target=stub.serve_forever, daemon=True).start()
        stub_url = f"http://127.0.0.1:{stub.server_port}/hook"
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            dead_port = sock.getsockname()[1]
        dead_url = f"http://127.0.0.1:{dead_port}/hook"
        from http.server import SimpleHTTPRequestHandler

        class _Quiet(SimpleHTTPRequestHandler):
            def log_message(self, *_args):
                pass

        frontend = ThreadingHTTPServer(
            ("127.0.0.1", 0),
            functools.partial(_Quiet, directory=str(snapshot / "mainfiles/frontend")))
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
            DATABASE_URL="sqlite+aiosqlite:///" + str(backend_cwd / "probe.db"),
            ALLOWED_ORIGINS=json.dumps([frontend_url, frontend_alias]),
            FEATURE_MCP="false", FEATURE_LEARNING="true",
            OLLAMA_AUTO_START="false",
            VOICE_TTS_ENGINE="none", VOICE_STT_ENGINE="none",
            IMAGE_GEN_ENGINE="none",
            WORKSPACE_ROOT=str(code_workspace))
        backend = Backend(snapshot, port, env, backend_cwd)
        try:
            backend.start("backend.log")
            return _probe(frontend_url, backend_url, backend, stub_url, dead_url)
        finally:
            backend.stop()
            frontend.shutdown()
            frontend.server_close()
            stub.shutdown()
            stub.server_close()


def _ensure_logged_in(page, frontend_url):
    try:
        page.locator("#authUsername").wait_for(state="visible", timeout=3000)
    except Exception:  # noqa: BLE001 — no login form; session restoring
        page.wait_for_selector("#authOverlay.hidden", state="attached", timeout=30000)
        expect(page.locator("#messageInput")).to_be_visible(timeout=30000)
        return
    page.locator("#authUsername").fill("p329probe")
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


def _open_automations(page):
    _open_tab(page, "work.agents", "[data-agentsub='automations']")
    page.locator("[data-agentsub='automations']").click()
    expect(page.locator("#intgList")).to_be_visible(timeout=15000)


def _probe(frontend_url, backend_url, backend, stub_url, dead_url) -> int:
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
                "username": "p329probe", "password": "Probe-Test-Password-123"})
            assert status in (200, 201), f"register failed: {status}"
            page.goto(frontend_url, wait_until="domcontentloaded", timeout=60000)
            _ensure_logged_in(page, frontend_url)

            # ============ Check 1: integration in UI + Test post ========
            print("CHECK 1: create webhook-out integration in the UI, Test it")
            _open_automations(page)
            expect(page.locator("#intgList")).to_contain_text(
                "No integrations yet.", timeout=30000)
            page.locator("#intgNew").click()
            expect(page.locator("#intgForm")).to_be_visible(timeout=15000)
            page.locator("#intgForm select[name='type']").select_option("webhook_out")
            page.locator("#intgForm [name='name']").fill("Probe stub sink")
            page.locator("#intgForm [name='target']").fill(stub_url)
            page.locator("#intgForm button[type='submit']").click()
            integration = wait_until(
                "integration to appear in the list",
                lambda: [i for i in api_get(page, "/automation-integrations").get("integrations", [])
                         if i.get("name") == "Probe stub sink"],
                timeout=30)[0]
            intg_id = integration["id"]
            print(f"  integration created: {intg_id} -> {stub_url}")
            card = page.locator(f"#intgList .hub-card[data-id='{intg_id}']")
            expect(card).to_be_visible(timeout=30000)
            expect(card).to_contain_text("webhook_out")
            expect(card).to_contain_text("all triggered runs")
            card.locator("[data-act='test']").click()
            expect(page.locator("body")).to_contain_text(
                "Test posted", timeout=30000)

            def test_posted():
                with StubHandler.lock:
                    posts = [p for p in StubHandler.received
                             if p["json"].get("event") == "test"]
                return posts[0] if posts else None

            test_post = wait_until("stub to receive the test post",
                                   test_posted, timeout=30)
            assert test_post["json"].get("run_id") is None, (
                f"test post carried a run id: {test_post['json']}")
            with StubHandler.lock:
                assert len([p for p in StubHandler.received
                            if p["json"].get("event") == "test"]) == 1, (
                    "Test posted more than once")
            expect(card.locator("[data-attempts]")).to_contain_text(
                "test post: posted", timeout=30000)
            page.screenshot(path=str(ARTIFACTS / "integration-test-posted.png"))
            print("PASS check 1: Test posted exactly once; UI attempts show it")

            # ============ Check 2: trigger fire -> result posted ========
            print("CHECK 2: trigger Fire now posts the run result to the stub")
            # Setup via the BROWSER's own apiFetch (not a second _api
            # login — a fresh login invalidates the browser's session,
            # "keep only the latest", and the UI's later fetches 401).
            auto = page.evaluate(
                "async (body) => { const {apiFetch} = await import('/js/shared/http.js');"
                " const r = await apiFetch('/automations', {method: 'POST',"
                " headers: {'Content-Type': 'application/json'},"
                " body: JSON.stringify(body)});"
                " return {status: r.status, json: await r.json()}; }",
                {"name": "P3-29 probe briefing", "trigger": "daily",
                 "action": "briefing", "config": {"include": ["tasks"]}})
            assert auto["status"] == 201, f"automation setup failed: {auto}"
            auto_id = auto["json"]["id"]
            page.locator("#trgNew").click()
            expect(page.locator("#trgForm")).to_be_visible(timeout=15000)
            page.locator("#trgForm [name='name']").fill("Probe result trigger")
            page.locator("#trgForm select[name='kind']").select_option("api")
            page.locator("#trgForm select[name='target_id']").select_option(auto_id)
            page.locator("#trgForm button[type='submit']").click()
            trigger = wait_until(
                "trigger to appear in the list",
                lambda: [t for t in api_get(page, "/run-triggers").get("triggers", [])
                         if t.get("name") == "Probe result trigger"],
                timeout=30)[0]
            trigger_id = trigger["id"]
            print(f"  trigger created: {trigger_id} -> automation {auto_id}")
            trg_card = page.locator(f"#trgList .hub-card[data-id='{trigger_id}']")
            expect(trg_card).to_be_visible(timeout=30000)
            trg_card.locator("[data-act='fire']").click()
            expect(page.locator("body")).to_contain_text(
                "Trigger fired", timeout=60000)

            def run_posted():
                with StubHandler.lock:
                    posts = [p for p in StubHandler.received
                             if p["json"].get("event") == "run_finished"]
                return posts[0] if posts else None

            run_post = wait_until("stub to receive the run result",
                                  run_posted, timeout=60)
            run_id = run_post["json"].get("run_id")
            assert run_id and run_id.startswith("run-"), (
                f"run post has no run id: {run_post['json']}")
            assert run_post["json"].get("status") == "done", (
                f"unexpected run status in post: {run_post['json']}")
            assert run_post["json"].get("trigger_id") == trigger_id, (
                f"post trigger mismatch: {run_post['json']}")
            # Bounded payload: exactly the documented keys, no message text.
            assert set(run_post["json"]) == {
                "source", "event", "run_id", "trigger_id", "status",
                "tokens", "cost_usd", "finished_at"}, (
                f"unexpected payload keys: {sorted(run_post['json'])}")
            with StubHandler.lock:
                assert len([p for p in StubHandler.received
                            if p["json"].get("event") == "run_finished"]) == 1, (
                    "run result posted more than once")
            expect(card.locator("[data-attempts]")).to_contain_text(
                f"run {run_id} · done: posted", timeout=30000)
            page.screenshot(path=str(ARTIFACTS / "integration-run-posted.png"))
            print(f"PASS check 2: run {run_id} posted exactly once "
                  f"(status done); UI attempts show it")

            # ============ Check 3: failing endpoint, run unaffected =====
            print("CHECK 3: failing endpoint retries boundedly; run still fires")
            page.locator("#intgNew").click()
            expect(page.locator("#intgForm")).to_be_visible(timeout=15000)
            page.locator("#intgForm select[name='type']").select_option("webhook_out")
            page.locator("#intgForm [name='name']").fill("Probe dead sink")
            page.locator("#intgForm [name='target']").fill(dead_url)
            page.locator("#intgForm button[type='submit']").click()
            dead = wait_until(
                "dead integration to appear in the list",
                lambda: [i for i in api_get(page, "/automation-integrations").get("integrations", [])
                         if i.get("name") == "Probe dead sink"],
                timeout=30)[0]
            dead_id = dead["id"]
            print(f"  dead integration created: {dead_id} -> {dead_url}")
            dead_card = page.locator(f"#intgList .hub-card[data-id='{dead_id}']")
            expect(dead_card).to_be_visible(timeout=30000)
            trg_card.locator("[data-act='fire']").click()
            expect(page.locator("body")).to_contain_text(
                "Trigger fired", timeout=60000)

            def dead_failed():
                attempts = api_get(
                    page, f"/automation-integrations/{dead_id}/attempts"
                ).get("attempts", [])
                failed = [a for a in attempts if a.get("status") == "failed"]
                return failed[0] if failed else None

            failed = wait_until("dead integration attempt to fail",
                                dead_failed, timeout=60)
            assert failed["attempts"] == 3, (
                f"expected exactly 3 bounded tries, got {failed['attempts']}")
            assert failed["run_id"] and failed["run_id"].startswith("run-"), (
                f"failed attempt has no run id: {failed}")
            # The good integration posted the second run too; the dead
            # one posted nothing to the stub.
            with StubHandler.lock:
                finished = [p for p in StubHandler.received
                            if p["json"].get("event") == "run_finished"]
            assert len(finished) == 2, (
                f"expected 2 run posts on the stub, got {len(finished)}")
            assert failed["run_id"] == finished[1]["json"]["run_id"], (
                "failed attempt's run is not the second fired run")
            expect(dead_card.locator("[data-attempts]")).to_contain_text(
                "failed after 3 tries", timeout=30000)
            page.screenshot(path=str(ARTIFACTS / "integration-failed-attempt.png"))
            print(f"PASS check 3: run {failed['run_id']} still fired; dead "
                  f"endpoint failed after exactly 3 tries, recorded in the UI")

            assert not page_errors, f"page errors: {page_errors}"
            print("PASS: all P3-29 probe checks passed (0 page errors)")
            return 0
        finally:
            browser.close()


if __name__ == "__main__":
    raise SystemExit(main())
