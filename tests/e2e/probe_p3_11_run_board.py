"""Standalone browser probe for batch P3-11 (live run board).

Drives the P3-11 surfaces end to end in the REAL browser against a fresh
scratch DB with the mock provider (no live keys, no user data):

1. isolated source snapshot + fresh sqlite DB + mock provider;
2. pre-run estimate: the Code Agent view's Estimate button shows the
   scored provider choice + its audit log before any run starts;
3. gated lifecycle run: a run configured to pause before Build shows
   its board lighting up as stages land, then waits at the gate — the
   board says what is waiting and why — and Approve from the board
   resumes it to completion;
4. replay: on the finished run, the board's Replay slider scrubs the
   recorded step timestamps and stages re-light in recorded order;
5. reject: a second gated run (pause before Review) ends as denied
   when Reject is answered from the board.

The mock answers in-process in milliseconds, so — like the P3-3 probe —
each agent turn is slowed 2 s so the run stays live long enough to
observe the board lighting up (a real model turn takes far longer;
this only widens the observation window — no product code is touched).

Run:
    .venv-linux/bin/python -u tests/e2e/probe_p3_11_run_board.py
Screenshots + backend logs land in test-results/p3-11-probe/ (internal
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
ARTIFACTS = ROOT / "test-results" / "p3-11-probe"

# Lifecycle task: 7 stages x bounded turns, so the run stays live long
# enough to watch the board light up (a plain mock run finishes in ~1 s).
TASK = ("Read file greet.py and use the existing greeting helper to "
        "add a farewell helper beside it.")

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
# 7-stage lifecycle run would finish before the board could be observed.
# Sleep 2 s per agent turn so the run stays live for ~30 s (a real model
# turn takes far longer; this only widens the observation window — no
# product code is touched).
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
    with tempfile.TemporaryDirectory(prefix="sangam-p311-") as temporary:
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
            DATABASE_URL=f"sqlite+aiosqlite:///{snapshot}/probe.db",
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
    try:
        page.locator("#authUsername").wait_for(state="visible", timeout=3000)
    except Exception:  # noqa: BLE001 — no login form; session restoring
        page.wait_for_selector("#authOverlay.hidden", state="attached", timeout=30000)
        expect(page.locator("#messageInput")).to_be_visible(timeout=30000)
        return
    page.locator("#authUsername").fill("p311probe")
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


def _find_lifecycle_run(page, exclude=None):
    runs = api_get(page, "/runs?limit=10").get("runs", [])
    for r in runs:
        if str(r.get("title", "")).startswith("Lifecycle:") and r.get("id") != exclude:
            return r
    return None


def _board(page, run_id):
    return api_get(page, f"/runs/{run_id}/board")


def _open_run_detail(page, run_id):
    _open_tab(page, "work.activity", "#runHistory")
    page.locator("#runsRefresh").click()
    details_el = page.locator(f"[data-run-detail='{run_id}']")
    expect(details_el).to_be_visible(timeout=30000)
    details_el.locator("summary").click()
    body = details_el.locator("[data-run-detail-body]")
    expect(body.locator("[data-run-board]")).to_be_visible(timeout=30000)
    return body


def _set_slider(page, body, value):
    body.locator("[data-replay-slider]").evaluate(
        "(el, v) => { el.value = String(v);"
        " el.dispatchEvent(new Event('input', {bubbles: true})); }", value)


def _stage_status(body, stage_id):
    return body.locator(
        f"[data-board-stage='{stage_id}']").get_attribute("data-board-status")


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
                "username": "p311probe", "password": "Probe-Test-Password-123"})
            assert status in (200, 201), f"register failed: {status}"
            page.goto(frontend_url, wait_until="domcontentloaded", timeout=60000)
            _ensure_logged_in(page, frontend_url)

            # ============ Check 1: pre-run estimate =====================
            print("CHECK 1: pre-run estimate shows the scored provider choice")
            _open_tab(page, "work.code", "#caTask")
            page.locator("#caEstimate").click()
            expect(page.locator("#caEstimateOut")).to_contain_text(
                "Provider", timeout=30000)
            estimate_text = page.locator("#caEstimateOut").inner_text()
            assert "Scored:" in estimate_text, (
                f"estimate lacks the scored audit log: {estimate_text!r}")
            assert "No provider fits" not in estimate_text, (
                f"estimate refused with the mock catalog: {estimate_text!r}")
            print(f"  estimate: {estimate_text[:200]}")
            print("PASS check 1: estimate shows provider + scored audit log")

            # ============ Check 2: gated run + board lights up =========
            print("CHECK 2: gated lifecycle run — board lights up, waits at Build")
            page.locator("#caTask").fill(TASK)
            page.locator("#caLifecycle").check()
            expect(page.locator("#caGates")).not_to_have_class(
                re.compile("hidden"), timeout=15000)
            page.locator('#caGates [data-gate-stage="build"]').check()
            page.locator("#caRun").click()

            run = wait_until("lifecycle run to appear",
                             lambda: _find_lifecycle_run(page), timeout=60)
            run_id = run["id"]
            print(f"  gated run started: {run_id}")

            def waiting_at_build():
                board = _board(page, run_id)
                waiting = board.get("waiting") or {}
                if waiting.get("stage") == "build":
                    return board
                return None

            board = wait_until("board to wait at the Build gate",
                               waiting_at_build, timeout=180)
            stages = {s["id"]: s for s in board["stages"]}
            assert [stages[s]["status"] for s in ("clarify", "design", "plan")] == [
                "done", "done", "done"], (
                f"stages before the gate are not done: "
                f"{[(s, stages[s]['status']) for s in stages]}")
            assert stages["build"]["status"] == "pending", (
                f"build stage should be pending at its gate: {stages['build']}")
            assert "Build" in (board["waiting"] or {}).get("reason", ""), (
                f"board does not say why it waits: {board['waiting']!r}")
            print(f"  board waiting: {board['waiting']['reason'][:100]}")

            body = _open_run_detail(page, run_id)
            expect(body).to_contain_text("Waiting for approval", timeout=30000)
            expect(body).to_contain_text("Build", timeout=30000)
            expect(body.locator("[data-board-stage='clarify']")).to_have_attribute(
                "data-board-status", "done")
            page.screenshot(path=str(ARTIFACTS / "board-waiting.png"))
            print("PASS check 2: board lit clarify/design/plan, waits at Build with reason")

            # ============ Check 3: Approve from the board ==============
            print("CHECK 3: Approve from the board resumes the run")
            body.locator("[data-gate-decide='approve']").click()
            expect(page.locator("body")).to_contain_text("Approved", timeout=30000)

            def run_done():
                r = api_get(page, f"/runs/{run_id}")
                return r if r.get("status") == "done" else None

            wait_until("gated run to finish after Approve",
                       run_done, timeout=180)
            body.locator("[data-board-refresh]").click()
            expect(body.locator("[data-board-stage='build']")).to_have_attribute(
                "data-board-status", "done", timeout=30000)
            expect(body.locator("[data-board-stage='finish']")).to_have_attribute(
                "data-board-status", "done", timeout=30000)
            assert "Waiting for approval" not in body.inner_text(), (
                "gate panel still shown after the run finished")
            print("PASS check 3: approved from the board, run finished, all stages done")

            # ============ Check 4: replay scrubs the timeline ==========
            print("CHECK 4: replay slider re-lights stages in recorded order")
            board = _board(page, run_id)
            timeline = board.get("timeline") or []
            assert len(timeline) >= 7, f"timeline too short: {len(timeline)}"
            assert all(t.get("ts") for t in timeline), (
                f"recorded steps lack timestamps: {timeline[:3]}")
            expect(body.locator("[data-replay-slider]")).to_be_visible(timeout=30000)
            slider = body.locator("[data-replay-slider]")
            assert int(slider.get_attribute("max")) == len(timeline), (
                f"slider max {slider.get_attribute('max')} != timeline {len(timeline)}")
            # Position 0: nothing has happened yet.
            _set_slider(page, body, 0)
            assert _stage_status(body, "clarify") == "pending", (
                "clarify lit at replay position 0")
            # Just past the clarify-completed step: clarify done, design pending.
            clarify_done = next(
                i for i, t in enumerate(timeline)
                if t.get("stage") == "clarify" and t.get("stage_status") == "completed")
            _set_slider(page, body, clarify_done + 1)
            assert _stage_status(body, "clarify") == "done", (
                "clarify not done at its recorded completion position")
            assert _stage_status(body, "design") == "pending", (
                "design lit before its recorded start")
            # End: everything done again, in recorded order.
            _set_slider(page, body, len(timeline))
            for stage in ("clarify", "design", "plan", "build", "test", "review", "finish"):
                assert _stage_status(body, stage) == "done", (
                    f"{stage} not done at the end of replay")
            page.screenshot(path=str(ARTIFACTS / "board-replay.png"))
            print(f"PASS check 4: replay over {len(timeline)} recorded steps, "
                  "stages re-light in recorded order")

            # ============ Check 5: Reject ends the run as denied =======
            print("CHECK 5: Reject from the board ends the run as denied")
            _open_tab(page, "work.code", "#caTask")
            page.locator("#caTask").fill(TASK)
            page.locator("#caLifecycle").check()
            expect(page.locator("#caGates")).not_to_have_class(
                re.compile("hidden"), timeout=15000)
            # The gate checkboxes persist across runs (form state, like
            # the task text) — check 2 left Build checked. Clear them
            # all first so this run gates ONLY at Review; otherwise
            # the run pauses at Build and never reaches Review.
            for box in page.locator("#caGates [data-gate-stage]").all():
                if box.is_checked():
                    box.uncheck()
            page.locator('#caGates [data-gate-stage="review"]').check()
            page.locator("#caRun").click()

            run2 = wait_until("second lifecycle run to appear",
                              lambda: _find_lifecycle_run(page, exclude=run_id),
                              timeout=60)
            run2_id = run2["id"]
            print(f"  second gated run started: {run2_id}")

            def waiting_at_review():
                board = _board(page, run2_id)
                waiting = board.get("waiting") or {}
                if waiting.get("stage") == "review":
                    return board
                return None

            wait_until("board to wait at the Review gate",
                       waiting_at_review, timeout=240)
            body2 = _open_run_detail(page, run2_id)
            expect(body2).to_contain_text("Waiting for approval", timeout=30000)
            body2.locator("[data-gate-decide='reject']").click()
            expect(page.locator("body")).to_contain_text("Rejected", timeout=30000)

            def run_denied():
                r = api_get(page, f"/runs/{run2_id}")
                return r if r.get("status") == "denied" else None

            denied = wait_until("run to end as denied after Reject",
                                run_denied, timeout=120)
            assert "review" in (denied.get("error") or "").lower(), (
                f"denied run error does not name the gate: {denied.get('error')!r}")
            board2 = _board(page, run2_id)
            stages2 = {s["id"]: s for s in board2["stages"]}
            assert stages2["build"]["status"] == "done", (
                "build should be done before the review gate")
            assert stages2["review"]["status"] in ("pending", "interrupted"), (
                f"review should not be done after Reject: {stages2['review']}")
            page.screenshot(path=str(ARTIFACTS / "board-denied.png"))
            print("PASS check 5: rejected from the board, run ended as denied")

            assert not page_errors, f"page errors: {page_errors}"
            print("PASS: all P3-11 probe checks passed")
            return 0
        finally:
            browser.close()


if __name__ == "__main__":
    raise SystemExit(main())
