"""Standalone browser probe for batch P3-31 (team mailbox + kanban board
+ live per-agent monitor).

Drives the P3-31 surfaces end to end in the REAL browser against a fresh
scratch DB with the mock provider (no live keys, no user data):

1. isolated source snapshot + fresh sqlite DB + mock provider;
2. Teams tab: the mailbox/board/monitor section renders;
3. mailbox: send researcher -> fact-checker from the UI; the
   fact-checker's inbox shows the message with unread (1); switching
   the agent to researcher shows an empty inbox (never the other's mail);
   mark read clears the unread count;
4. board: add a task from the UI, move it doing -> done through the
   card's move control; the API board then shows it in ``done``;
5. monitor: switch the researcher's model from the UI, restart the
   researcher on a task from the UI; the monitor row shows the new run
   id with state ``done`` (a real run row, via the API);
6. crew monitor: a real crew run (mock loop) on a scratch repo, started
   through the API; its monitor rows carry the workers' real run rows
   and tokens; restarting a worker creates a new run row.

Run:
    .venv-linux/bin/python -u tests/e2e/probe_p3_31_team_mailbox_board.py
Screenshots + backend logs land in test-results/p3-31-probe/ (internal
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
ARTIFACTS = ROOT / "test-results" / "p3-31-probe"

TEAM = "research"
SUBJECT = "Verify this claim"
BODY = "The claim needs a source before we publish."
TASK_TITLE = "Probe board task"
RESTART_TASK = "Say hello in one short line."

BOOT = """
import faulthandler; faulthandler.enable()
from unittest.mock import AsyncMock
import backend.providers.ollama as local_provider
local_provider.OllamaProvider.list_models = AsyncMock(return_value=[])
from backend import providers
providers.fetch_ollama_models = AsyncMock(return_value=[])
from backend.providers import model_discovery
model_discovery._ollama_reachable = AsyncMock(return_value=False)
from backend.providers import mock_provider
orig = mock_provider.mock_model_info
def _mock_info():
    m = orig(); m.capabilities.tools = True; return m
mock_provider.mock_model_info = _mock_info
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


def api_post(page, path, body):
    return page.evaluate(
        "async ([p, b]) => { const {apiPost} = await import('/js/shared/http.js');"
        " return await (await apiPost(p, b)).json(); }", [path, body])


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


def _git(*args, cwd):
    subprocess.run(["git", *args], cwd=cwd, check=True,
                   capture_output=True, text=True)


def main() -> int:
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="sangam-p331-") as temporary:
        snapshot = Path(temporary)
        paths = subprocess.check_output(
            ["git", "ls-files", "-z", "mainfiles"], cwd=ROOT).decode().split("\0")
        new_paths = subprocess.check_output(
            ["git", "ls-files", "--others", "--exclude-standard", "-z",
             "mainfiles/frontend/js", "mainfiles/backend"],
            cwd=ROOT).decode().split("\0")
        paths.extend(p for p in new_paths if p.endswith((".py", ".js", ".css")))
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
        demo_repo = code_workspace / "demo-repo"
        demo_repo.mkdir()
        _git("init", "-q", cwd=demo_repo)
        (demo_repo / "greet.py").write_text(
            "def greet(name):\n    return f'Hello {name}'\n", encoding="utf-8")
        _git("add", ".", cwd=demo_repo)
        _git("-c", "user.email=p331-probe@example.com",
             "-c", "user.name=P331 Probe",
             "commit", "-qm", "initial", cwd=demo_repo)
        backend_cwd = snapshot / "backend-cwd"
        backend_cwd.mkdir()
        env = {k: v for k, v in os.environ.items() if k.upper() in {
            "PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "USERPROFILE",
            "APPDATA", "LOCALAPPDATA", "HOME"}}
        env.update(
            TEST_MODE="1", SANGAM_MOCK_PROVIDER="1", PYTHONUNBUFFERED="1",
            PYTHONPATH=str(snapshot / "mainfiles"),
            MASTER_KEY=Fernet.generate_key().decode(),
            DATABASE_URL=f"sqlite+aiosqlite:///{snapshot}/backend-cwd/p331-probe.db",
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
    page.locator("#authUsername").fill("p331probe")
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
                "username": "p331probe", "password": "Probe-Test-Password-123"})
            assert status in (200, 201), f"register failed: {status}"
            page.goto(frontend_url, wait_until="domcontentloaded", timeout=60000)
            _ensure_logged_in(page, frontend_url)

            # ============ Check 1: Teams tab renders the section ============
            print("CHECK 1: Teams tab — mailbox/board/monitor section")
            _open_tab(page, "work.agents", "[data-agentsub='teams']")
            page.locator("[data-agentsub='teams']").click()
            expect(page.locator(".teams-mailbox-board")).to_be_visible(timeout=30000)
            expect(page.locator("#tmAgent option")).to_have_count(3, timeout=30000)
            print("  section visible, 3 agents (2 specialists + coordinator)")
            print("PASS check 1")

            # ============ Check 2: mailbox via the UI ============
            print("CHECK 2: mailbox — send researcher -> fact-checker")
            page.locator("#tmAgent").select_option("researcher")
            page.locator("#tmTo").select_option("fact-checker")
            page.locator("#tmSubject").fill(SUBJECT)
            page.locator("#tmBody").fill(BODY)
            page.locator("#tmSendForm button[type='submit']").click()
            expect(page.locator("[data-tm-send-status]")).to_have_text(
                "Message sent.", timeout=15000)
            # Fact-checker's inbox shows it with unread (1).
            page.locator("#tmAgent").select_option("fact-checker")
            expect(page.locator("[data-tm-messages]")).to_contain_text(
                SUBJECT, timeout=15000)
            expect(page.locator("[data-tm-unread]")).to_have_text("(1)", timeout=15000)
            # Mark read clears the unread count.
            page.locator("[data-tm-read]").click()
            expect(page.locator("[data-tm-unread]")).to_have_text("", timeout=15000)
            # Researcher's inbox: NOT visible.
            page.locator("#tmAgent").select_option("researcher")
            expect(page.locator("[data-tm-messages]")).to_contain_text(
                "No messages yet.", timeout=15000)
            print("PASS check 2: inbox visible to recipient only, mark read works")

            # ============ Check 3: board via the UI ============
            print("CHECK 3: board — add a task, move it doing -> done")
            page.locator("#tmTaskTitle").fill(TASK_TITLE)
            page.locator("#tmTaskForm button[type='submit']").click()
            card = page.locator(".tm-card", has_text=TASK_TITLE)
            expect(card).to_be_visible(timeout=15000)
            card.locator("[data-tm-move]").select_option("doing")
            expect(card).to_be_visible(timeout=15000)
            page.locator(".tm-card", has_text=TASK_TITLE).locator(
                "[data-tm-move]").select_option("done")
            board = wait_until("board shows the card done", lambda: (
                api_get(page, f"/teams/{TEAM}/board")
                if _board_card_col(page) == "done" else None), timeout=30)
            assert board is not None
            print("PASS check 3: card moved to done, API board agrees")

            # ============ Check 4: monitor — switch + restart via the UI ============
            print("CHECK 4: monitor — switch model, restart researcher")
            row = page.locator('tr[data-tm-agent-row="researcher"]')
            expect(row).to_be_visible(timeout=15000)
            row.locator("[data-tm-model]").select_option("mock::smoke-test")
            row.locator("[data-tm-switch]").click()
            expect(page.locator("[data-tm-monitor-status]")).to_contain_text(
                "switched to mock::smoke-test", timeout=15000)
            page.locator("#tmAgent").select_option("researcher")
            page.locator("#tmRestartTask").fill(RESTART_TASK)
            page.locator("#tmRestart").click()
            expect(page.locator("[data-tm-monitor-status]")).to_contain_text(
                "Restarted researcher", timeout=30000)

            def _restarted_run():
                mon = api_get(page, f"/teams/{TEAM}/monitor")
                by_id = {a["agent_id"]: a for a in mon.get("agents", [])}
                agent = by_id.get("researcher") or {}
                if agent.get("run_id") and agent.get("state") == "done":
                    return agent
                return None

            agent = wait_until("monitor shows the restarted run done",
                               _restarted_run, timeout=60)
            run = api_get(page, f"/runs/{agent['run_id']}")
            assert run["kind"] == "team" and run["status"] == "done", run
            assert run["model"] == "mock::smoke-test", run
            print(f"  restarted run {agent['run_id']} done, model mock::smoke-test")
            print("PASS check 4: switch + restart create a real done run row")

            # ============ Check 5: crew monitor via the API ============
            print("CHECK 5: crew monitor — real worker run rows + restart")
            crew = api_post(page, "/crew/runs", {
                "task": "Add a farewell helper", "repo": "demo-repo",
                "subtasks": ["Write the farewell helper"],
                "model": "mock::smoke-test", "keep_worktrees": True})
            assert crew["status"] == "done", crew
            worker = crew["workers"][0]
            assert worker["status"] == "done" and worker.get("run_id"), worker

            def _crew_monitor_done():
                mon = api_get(page, f"/crew/runs/{crew['id']}/monitor")
                by_id = {a["agent_id"]: a for a in mon.get("agents", [])}
                row = by_id.get(worker["id"]) or {}
                if row.get("run_id") == worker["run_id"] \
                        and row.get("state") == "done":
                    return row
                return None

            mrow = wait_until("crew monitor shows the worker done",
                              _crew_monitor_done, timeout=30)
            assert isinstance(mrow["tokens"], int) and mrow["tokens"] >= 0
            assert mrow["model"] == "mock::smoke-test", mrow
            restarted = api_post(
                page, f"/crew/runs/{crew['id']}/monitor/{worker['id']}/restart",
                {"model": "mock::smoke-test"})
            assert restarted["run_id"] != worker["run_id"], restarted
            assert restarted["status"] == "done", restarted
            print(f"  worker {worker['id']}: tokens {mrow['tokens']}, "
                  f"restart {restarted['run_id']}")
            print("PASS check 5: crew monitor rows are real; restart makes a new run")

            page.screenshot(path=str(ARTIFACTS / "teams-mailbox-board.png"))
            assert not page_errors, f"page errors: {page_errors}"
            print("ALL CHECKS PASSED, 0 page errors")
            return 0
        finally:
            browser.close()


def _board_card_col(page) -> str | None:
    board = api_get(page, f"/teams/{TEAM}/board")
    for col in board.get("columns", []):
        for card in col.get("cards", []):
            if card.get("title") == TASK_TITLE:
                return col["id"]
    return None


if __name__ == "__main__":
    raise SystemExit(main())
