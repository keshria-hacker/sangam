"""Standalone browser probe for batch P3-3 (run guardrails + resumable
runs + triggers).

Drives the P3-3 surfaces end to end in the REAL browser against a fresh
scratch DB with the mock provider (no live keys, no user data):

1. isolated source snapshot + fresh sqlite DB + mock provider;
2. crash mid-run: start a lifecycle code-agent run, SIGKILL the backend
   once >= 5 steps are checkpointed, restart it, and verify the run
   reconciles to ``interrupted`` with its steps kept, then Resume it
   from the Runs tab and verify a NEW linked run is issued (old run
   keeps its steps and status; new run shows the resumed-from link);
3. "Needs you" permission inbox renders in the Runs tab (empty state
   first, then a real ask-tier entry that is denied from the inbox);
4. trigger Fire now: create an API-kind trigger with an inline agent
   task from the Automations UI (off by default), fire it now, and
   confirm a run starts and last_fired_at advances;
5. destructive-command block: a code-agent task directing
   ``run_bash`` at ``shutdown -h now`` is blocked by the shell guard
   before execution, and the block is visible in the UI log.

The crash is a real process kill (SIGKILL, not a graceful stop): a
graceful SIGTERM would let uvicorn cancel the stream and close the run
as ``cancelled``, which is not the crash path. Startup reconciliation
marks the stale ``running`` row ``interrupted`` (D-P33-1).

Run:
    .venv-linux/bin/python -u tests/e2e/probe_p3_3_guardrails.py
Screenshots + backend logs land in test-results/p3-3-probe/ (internal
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
ARTIFACTS = ROOT / "test-results" / "p3-3-probe"

# Lifecycle task: 7 stages x bounded turns, so the run stays live long
# enough to kill mid-run (a plain mock run finishes in ~1 s).
TASK_CRASH = ("Read file greet.py and use the existing greeting helper to "
              "add a farewell helper beside it.")
TRIGGER_TASK = "Read file greet.py and report the greeting it defines."
# The mock provider's explicit JSON directive: the agent emits this exact
# tool call. Both commands run in the SCRATCH snapshot only, and the
# guard must stop them before execution — nothing destructive ever runs.
TASK_BLOCK = (
    "Please run this shell command for me:\n"
    "```json\n"
    '{"tool": "run_bash", "arguments": {"command": "shutdown -h now"}}\n'
    "```\n")
TASK_ASK = (
    "Please run this shell command for me:\n"
    "```json\n"
    '{"tool": "run_bash", "arguments": {"command": "rm -rf ./build"}}\n'
    "```\n")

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
# Probe-only slowdown: the mock answers in-process in milliseconds, so a
# 7-stage lifecycle run would finish before the kill lands. Sleep 2 s
# per agent turn so the run stays live for ~30 s and the crash lands
# reliably mid-run (a real model turn takes far longer; this only
# widens the kill window — no product code is touched).
import asyncio as _asyncio
from backend.providers import mock_provider as _mp
_orig_cwt = _mp.MockProvider.complete_with_tools
async def _slow_cwt(self, *args, **kwargs):
    await _asyncio.sleep(2.0)
    return await _orig_cwt(self, *args, **kwargs)
_mp.MockProvider.complete_with_tools = _slow_cwt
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
    """The probe backend: start, SIGKILL (crash), restart on the same
    port and DB, graceful stop."""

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

    def crash(self):
        """SIGKILL: the run row is left `running`, exactly like a real
        crash — no graceful stream cancel, no close_run."""
        assert self.proc is not None and self.proc.poll() is None
        self.proc.kill()
        self.proc.wait(timeout=10)
        self.proc = None
        if self.log_handle is not None:
            self.log_handle.close()
            self.log_handle = None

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
    with tempfile.TemporaryDirectory(prefix="sangam-p33-") as temporary:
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
        (code_workspace / "greet.py").write_text(
            "def greet(name):\n    return f'Hello {name}'\n", encoding="utf-8")
        backend_cwd = snapshot / "backend-cwd"
        backend_cwd.mkdir()
        env = {k: v for k, v in os.environ.items() if k.upper() in {
            "PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "USERPROFILE",
            "APPDATA", "LOCALAPPDATA", "HOME"}}
        env.update(
            TEST_MODE="1", SANGAM_MOCK_PROVIDER="1", PYTHONUNBUFFERED="1",
            PYTHONPATH=str(snapshot / "mainfiles"),
            MASTER_KEY=Fernet.generate_key().decode(),
            DATABASE_URL=f"sqlite+aiosqlite:///{snapshot.as_posix()}/probe.db",
            ALLOWED_ORIGINS=json.dumps([frontend_url, frontend_alias]),
            FEATURE_MCP="false", FEATURE_LEARNING="true",
            OLLAMA_AUTO_START="false",
            VOICE_TTS_ENGINE="none", VOICE_STT_ENGINE="none",
            IMAGE_GEN_ENGINE="none",
            WORKSPACE_ROOT=str(code_workspace))
        backend = Backend(snapshot, port, env, backend_cwd)
        try:
            backend.start("backend.log")
            return _probe(frontend_url, backend_url, backend, code_workspace)
        finally:
            backend.stop()
            frontend.shutdown()
            frontend.server_close()


def _ensure_logged_in(page, frontend_url):
    # #messageInput is visible-but-covered when logged out, so it
    # cannot prove a session: the auth overlay's state decides.
    # Right after a reload the overlay is briefly shown while the
    # stored session is verified and its inputs are not yet visible,
    # so first look for the login form briefly; only if it never
    # appears, wait for the overlay to hide (session restored).
    try:
        page.locator("#authUsername").wait_for(state="visible", timeout=3000)
    except Exception:  # noqa: BLE001 — no login form; session restoring
        # (state="attached": the selector matches once the class is set,
        # but a hidden overlay is never "visible".)
        page.wait_for_selector("#authOverlay.hidden", state="attached", timeout=30000)
        expect(page.locator("#messageInput")).to_be_visible(timeout=30000)
        return
    page.locator("#authUsername").fill("p33probe")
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


def _probe(frontend_url, backend_url, backend, code_workspace) -> int:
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
                "username": "p33probe", "password": "Probe-Test-Password-123"})
            assert status in (200, 201), f"register failed: {status}"
            page.goto(frontend_url, wait_until="domcontentloaded", timeout=60000)
            _ensure_logged_in(page, frontend_url)

            # ============ Check 1: crash mid-run -> interrupted + resume
            print("CHECK 1: crash mid-run -> interrupted + resume")
            _open_tab(page, "work.code", "#caTask")
            page.locator("#caTask").fill(TASK_CRASH)
            page.locator("#caLifecycle").check()
            page.locator("#caRun").click()

            def find_crash_run():
                runs = api_get(page, "/runs?limit=5").get("runs", [])
                for r in runs:
                    if str(r.get("title", "")).startswith("Lifecycle:"):
                        return r
                return None

            crash_run = wait_until("lifecycle run to appear running",
                                   find_crash_run, timeout=60)
            crash_id = crash_run["id"]
            print(f"  crash run started: {crash_id} status={crash_run.get('status')}")

            def checkpointed_steps():
                detail = api_get(page, f"/runs/{crash_id}")
                steps = detail.get("steps") or []
                return len(steps) if len(steps) >= 5 else None

            # Tight poll: with the mock slowdown the run lives ~30 s, but
            # kill the moment a checkpoint exists — never near the end.
            n_steps = wait_until(">= 5 checkpointed steps",
                                 checkpointed_steps, timeout=90, interval=0.25)
            print(f"  {n_steps} steps checkpointed before the crash")
            backend.crash()
            print("  backend SIGKILLed mid-run")
            backend.start("backend-restart.log")
            print("  backend restarted on the same port + DB")

            def reconciled():
                # Return the detail once the run leaves `running` so a
                # mistimed kill (run already `done`) fails fast with the
                # real status instead of burning the whole timeout.
                detail = api_get(page, f"/runs/{crash_id}")
                return detail if detail.get("status") != "running" else None

            detail = wait_until("run reconciled to interrupted",
                                reconciled, timeout=60)
            assert detail.get("status") == "interrupted", (
                f"run status after restart: {detail.get('status')} "
                f"(expected interrupted — the kill landed after the run "
                f"had already finished)")
            steps_after_crash = len(detail.get("steps") or [])
            assert steps_after_crash >= 5, (
                f"interrupted run kept only {steps_after_crash} steps")
            assert "restart" in (detail.get("error") or "").lower(), (
                f"unexpected interrupted error: {detail.get('error')!r}")
            print(f"  reconciled: status=interrupted, steps kept={steps_after_crash}, "
                  f"error={detail.get('error')!r}")

            page.reload(wait_until="domcontentloaded", timeout=60000)
            _ensure_logged_in(page, frontend_url)
            _open_tab(page, "work.activity", "#runHistory")
            expect(page.locator("#needsYouTitle")).to_be_visible()

            # ---- Check 4 (empty state): "Needs you" inbox renders ----
            print("CHECK 4a: 'Needs you' inbox renders (empty state)")
            expect(page.locator("#needsYou")).to_contain_text(
                "Nothing needs your decision right now.", timeout=30000)
            print("  inbox section present, empty state shown")

            # data-run-detail lives on the <details>, not the row: the
            # status badge + Resume button are on the parent <li>.
            details_el = page.locator(f"[data-run-detail='{crash_id}']")
            expect(details_el).to_be_visible(timeout=30000)
            row = details_el.locator("xpath=..")
            row_text = row.inner_text()
            assert "interrupted" in row_text.lower(), f"row lacks interrupted state: {row_text!r}"
            assert "progress was checkpointed" in row_text, f"row lacks checkpoint note: {row_text!r}"
            resume_btn = page.locator(f"[data-run-resume='{crash_id}']")
            expect(resume_btn).to_be_visible(timeout=15000)
            page.screenshot(path=str(ARTIFACTS / "runs-interrupted.png"))

            resume_btn.click()

            # NOTE: the GET /runs LIST rows carry no resumed_from (only
            # the detail endpoint has the resume edges), so poll the OLD
            # run's detail for its resumed_to link, then the new run's
            # detail for completion.
            def resumed_run_done():
                old = api_get(page, f"/runs/{crash_id}")
                resumed_to = old.get("resumed_to") or []
                if not resumed_to:
                    return None
                new = api_get(page, f"/runs/{resumed_to[0]}")
                return new if new.get("status") == "done" else None

            new_run = wait_until("resumed run to finish",
                                 resumed_run_done, timeout=180)
            new_id = new_run["id"]
            print(f"  resumed as NEW run {new_id}; old run untouched")
            old_detail = api_get(page, f"/runs/{crash_id}")
            assert old_detail.get("status") == "interrupted", (
                f"old run status changed: {old_detail.get('status')}")
            assert len(old_detail.get("steps") or []) == steps_after_crash, (
                "old run's checkpointed steps changed after resume")
            assert new_id in (old_detail.get("resumed_to") or []), (
                f"old run missing resumed_to link: {old_detail.get('resumed_to')}")
            new_detail = api_get(page, f"/runs/{new_id}")
            assert new_detail.get("resumed_from") == crash_id, (
                f"new run missing resumed_from: {new_detail.get('resumed_from')}")
            # UI: the new run's details show the resumed-from link.
            _open_tab(page, "work.activity", "#runHistory")
            new_row = page.locator(f"[data-run-detail='{new_id}']")
            expect(new_row).to_be_visible(timeout=30000)
            new_row.locator("summary").click()
            new_body = new_row.locator("[data-run-detail-body]")
            expect(new_body).to_contain_text(
                f"Resumed from run {crash_id}", timeout=30000)
            old_row = page.locator(f"[data-run-detail='{crash_id}']")
            expect(old_row).to_be_visible(timeout=30000)
            old_row.locator("summary").click()
            old_body = old_row.locator("[data-run-detail-body]")
            expect(old_body).to_contain_text(f"Resumed by {new_id}", timeout=30000)
            page.screenshot(path=str(ARTIFACTS / "runs-resumed-detail.png"))
            print("PASS check 1: crash -> interrupted (steps kept) -> Resume "
                  "issued a new linked run; old run unchanged")

            # ============ Check 2: trigger Fire now ====================
            print("CHECK 2: trigger Fire now from the Automations UI")
            _open_tab(page, "work.agents", "[data-agentsub='automations']")
            page.locator("[data-agentsub='automations']").click()
            expect(page.locator("#trgList")).to_be_visible(timeout=15000)
            expect(page.locator("#trgList")).to_contain_text(
                "No triggers yet.", timeout=30000)
            page.locator("#trgNew").click()
            expect(page.locator("#trgForm")).to_be_visible(timeout=15000)
            page.locator("#trgForm [name='name']").fill("Probe API trigger")
            page.locator("#trgForm select[name='kind']").select_option("api")
            page.locator("#trgForm select[name='target_kind']").select_option("agent_task")
            page.locator("#trgForm [name='task']").fill(TRIGGER_TASK)
            assert not page.locator("#trgForm [name='enabled']").is_checked(), (
                "trigger form defaulted to enabled — triggers must be off by default")
            page.locator("#trgForm button[type='submit']").click()
            triggers = wait_until(
                "trigger to appear in the list",
                lambda: [t for t in api_get(page, "/run-triggers").get("triggers", [])
                         if t.get("name") == "Probe API trigger"],
                timeout=30)
            trigger = triggers[0]
            trigger_id = trigger["id"]
            assert trigger["enabled"] is False, "trigger created enabled"
            assert trigger["last_fired_at"] is None, "trigger already fired?"
            card = page.locator(f"#trgList .hub-card[data-id='{trigger_id}']")
            expect(card).to_be_visible(timeout=30000)
            expect(card).to_contain_text("API call")
            expect(card.locator("[data-act='toggle']")).not_to_be_checked()
            print(f"  trigger created off-by-default: {trigger_id}")
            card.locator("[data-act='fire']").click()
            expect(page.locator("body")).to_contain_text(
                "Trigger fired", timeout=60000)

            def fired():
                t = api_get(page, f"/run-triggers/{trigger_id}")
                return t if t.get("last_fired_at") else None

            fired_trigger = wait_until("trigger last_fired_at to advance",
                                       fired, timeout=60)
            print(f"  last_fired_at={fired_trigger['last_fired_at']}")

            def trigger_run_done():
                runs = api_get(page, "/runs?limit=10").get("runs", [])
                for r in runs:
                    if str(r.get("title", "")).startswith(f"[trigger:{trigger_id}]"):
                        return r
                return None

            trig_run = wait_until("trigger run to appear",
                                  trigger_run_done, timeout=60)
            assert trig_run.get("status") == "done", (
                f"trigger run status: {trig_run.get('status')}")
            # The card renders last/next fire as icon spans (title
            # attributes, humanized text) — "just now" under the
            # "Last fired" span is the UI evidence the fire landed.
            expect(card.locator("[title='Last fired']")).to_contain_text(
                "just now", timeout=30000)
            page.screenshot(path=str(ARTIFACTS / "trigger-fired.png"))
            print(f"PASS check 2: Fire now started run {trig_run['id']} "
                  f"(status done); last_fired_at recorded")

            # ============ Check 3: destructive command blocked =========
            print("CHECK 3: destructive shell command blocked in the UI")
            _open_tab(page, "work.code", "#caTask")
            assert not page.locator("#caLifecycle").is_checked()
            page.locator("#caTask").fill(TASK_BLOCK)
            page.locator("#caRun").click()
            expect(page.locator("[data-ca-phase]")).to_have_text(
                "Done", timeout=120000)
            # tool_result steps render inside a COLLAPSED <details>, so
            # inner_text (rendered text) hides the content: assert on
            # textContent, then expand the result so the block is
            # visibly shown in the screenshot too. (The guard step is
            # not classed rl-error — its text has no '"error"' JSON —
            # so the selector is details.rl-result, not rl-error.)
            log_text = page.locator(".ca-log").evaluate("el => el.textContent")
            assert "Blocked by shell guard" in log_text, (
                f"block message missing from code-agent log: {log_text[:500]!r}")
            result_summary = page.locator(".ca-log details.rl-result summary").first
            if result_summary.count():
                result_summary.click()
            log_visible = page.locator(".ca-log").inner_text()
            print(f"  UI log shows: {[l for l in log_visible.splitlines() if 'Blocked' in l or 'Denied' in l]}")

            def block_run():
                runs = api_get(page, "/runs?limit=5").get("runs", [])
                for r in runs:
                    if "shutdown" in str(r.get("title", "")):
                        return r
                return None

            block_run_row = wait_until("blocked run in history",
                                       block_run, timeout=30)
            block_detail = api_get(page, f"/runs/{block_run_row['id']}")
            block_steps = [s for s in block_detail.get("steps", [])
                           if "Blocked by shell guard" in str(s.get("content", ""))]
            assert block_steps, (
                f"no 'Blocked by shell guard' step in durable run steps: "
                f"{[s.get('content') for s in block_detail.get('steps', [])][:6]}")
            assert (code_workspace / "greet.py").is_file(), (
                "workspace file vanished — the destructive command ran?!")
            page.screenshot(path=str(ARTIFACTS / "shell-guard-blocked.png"))
            print("PASS check 3: 'shutdown -h now' blocked by the shell guard "
                  "before execution; block visible in the UI log and the "
                  "durable run steps; scratch workspace intact")

            # ============ Check 4b: ask-tier -> inbox entry -> Deny ====
            print("CHECK 4b: ask-tier command lands in the 'Needs you' inbox")
            page.locator("#caTask").fill(TASK_ASK)
            page.locator("#caRun").click()

            def pending_approval():
                data = api_get(page, "/approvals/pending")
                approvals = data.get("approvals") or []
                return approvals[0] if approvals else None

            approval = wait_until("approval to appear in the inbox",
                                  pending_approval, timeout=90)
            approval_id = approval["id"]
            assert approval.get("tool") == "run_bash", (
                f"unexpected approval tool: {approval.get('tool')}")
            print(f"  pending approval {approval_id} for run_bash "
                  f"(rm -rf ./build), run={approval.get('run_id')}")
            _open_tab(page, "work.activity", "#runHistory")
            # NOTE (observation, not a probe failure): openToolTab reuses
            # an already-open Runs tab without re-rendering, and the 5 s
            # interval refreshes live runs only — so a fresh approval
            # does not appear in the inbox until Refresh. Use the
            # user-visible Refresh path to reload it.
            page.locator("#runsRefresh").click()
            expect(page.locator("#needsYou")).to_contain_text(
                "run_bash", timeout=30000)
            page.screenshot(path=str(ARTIFACTS / "needs-you-inbox.png"))
            deny_btn = page.locator(
                f"#needsYou [data-approve='{approval_id}'][data-approved='false']")
            expect(deny_btn).to_be_visible(timeout=15000)
            deny_btn.click()
            expect(page.locator("body")).to_contain_text("Denied", timeout=30000)

            def ask_run_done():
                runs = api_get(page, "/runs?limit=5").get("runs", [])
                for r in runs:
                    if "rm -rf ./build" in str(r.get("title", "")):
                        if r.get("status") == "done":
                            return r
                return None

            ask_run = wait_until("ask-tier run to finish after Deny",
                                 ask_run_done, timeout=180)
            ask_detail = api_get(page, f"/runs/{ask_run['id']}")
            denied_steps = [s for s in ask_detail.get("steps", [])
                            if "Denied by user" in str(s.get("content", ""))]
            assert denied_steps, (
                "no 'Denied by user' step after denying from the inbox")
            # Inbox drains again once the decision is recorded.
            expect(page.locator("#needsYou")).to_contain_text(
                "Nothing needs your decision right now.", timeout=30000)
            print("PASS check 4b: ask-tier 'rm -rf ./build' waited in the "
                  "inbox, Deny recorded, run finished with 'Denied by user', "
                  "inbox empty again")

            assert not page_errors, f"page errors: {page_errors}"
            print("PASS: all P3-3 probe checks passed")
            return 0
        finally:
            browser.close()


if __name__ == "__main__":
    raise SystemExit(main())
