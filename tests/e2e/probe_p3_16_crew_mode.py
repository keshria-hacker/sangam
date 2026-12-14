"""Standalone browser probe for batch P3-16 (crew mode).

Drives the P3-16 surfaces end to end in the REAL browser against a fresh
scratch DB with the mock provider (no live keys, no user data):

1. isolated source snapshot + fresh sqlite DB + mock provider;
2. a scratch git repo (demo-repo) is created in the workspace;
3. start a crew run from the Runs tab UI (task + repo + two sub-tasks,
   keep-worktrees on): the crew appears with two workers, each with its
   own git worktree — verified through the API, on disk, and with
   `git worktree list`;
4. isolation: a marker written into worker 1's worktree is invisible to
   worker 2's tree and to the main checkout; each worker's result.md is
   in its own tree only, never in the main checkout;
5. results merge back into the coordinator chat: the coordinator run's
   transcript carries one attributed answer step per worker plus the
   merged synthesis, and the UI crew detail shows the coordinator merge
   with both workers;
6. line-anchored review: a note on result.md line 1 is kept (and shown),
   via the UI review form.

The mock answers in-process in milliseconds, so — like the P3-11 probe —
each agent turn is slowed 2 s so the crew stays live long enough to
observe the workers appearing (a real model turn takes far longer; this
only widens the observation window — no product code is touched).

Run:
    .venv-linux/bin/python -u tests/e2e/probe_p3_16_crew_mode.py
Screenshots + backend logs land in test-results/p3-16-probe/ (internal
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
ARTIFACTS = ROOT / "test-results" / "p3-16-probe"

TASK = "Add a farewell helper beside greet"
SUBTASKS = "Write the farewell helper\nAdd a test for the farewell helper"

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
# 2-worker crew would finish before the workers could be observed.
# Sleep 2 s per agent turn so the crew stays live for ~10 s (a real model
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


def _git(*args, cwd):
    subprocess.run(["git", *args], cwd=cwd, check=True,
                   capture_output=True, text=True)


def main() -> int:
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="sangam-p316-") as temporary:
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
        demo_repo = code_workspace / "demo-repo"
        demo_repo.mkdir()
        _git("init", "-q", cwd=demo_repo)
        (demo_repo / "greet.py").write_text(
            "def greet(name):\n    return f'Hello {name}'\n", encoding="utf-8")
        _git("add", ".", cwd=demo_repo)
        _git("-c", "user.email=crew-probe@example.com",
             "-c", "user.name=Crew Probe",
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
            DATABASE_URL=f"sqlite+aiosqlite:///{backend_cwd}/probe.db",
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
    page.locator("#authUsername").fill("p316probe")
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
                "username": "p316probe", "password": "Probe-Test-Password-123"})
            assert status in (200, 201), f"register failed: {status}"
            page.goto(frontend_url, wait_until="domcontentloaded", timeout=60000)
            _ensure_logged_in(page, frontend_url)

            # ============ Check 1: start a crew run from the UI =========
            print("CHECK 1: start a crew run from the Runs tab")
            _open_tab(page, "work.activity", "#runHistory")
            # P7-UI-1: creation form collapses below the crew list.
            page.locator("[data-crew-create] > summary").click()
            expect(page.locator("#crewTask")).to_be_visible(timeout=15000)
            page.locator("#crewTask").fill(TASK)
            page.locator("#crewRepo").fill("demo-repo")
            page.locator("#crewSubtasks").fill(SUBTASKS)
            page.locator("[data-crew-form] [name='keep']").check()
            page.locator("#crewStart").click()
            print("  crew start clicked")

            def crew_appeared():
                crews = api_get(page, "/crew/runs").get("crews", [])
                return crews[0] if crews else None

            crew = wait_until("crew to appear", crew_appeared, timeout=60)
            crew_id = crew["id"]
            print(f"  crew appeared: {crew_id} (status {crew['status']})")
            workers = crew.get("workers") or []
            assert len(workers) == 2, f"expected 2 workers, got {workers!r}"
            paths = [w["worktree"]["path"] for w in workers]
            assert len(set(paths)) == 2, f"worktree paths not distinct: {paths}"
            branches = [w["worktree"]["branch"] for w in workers]
            assert len(set(branches)) == 2
            for w in workers:
                assert w["worktree"]["rel"].startswith("worktrees/crew-"), (
                    f"worktree not under the workspace worktrees dir: {w['worktree']!r}")
            print(f"  workers: {[(w['subtask'], w['worktree']['rel']) for w in workers]}")
            print("PASS check 1: crew started from the UI, 2 workers with distinct worktrees")

            # ============ Check 2: workers are real git worktrees =======
            print("CHECK 2: worktrees are real git worktrees of demo-repo")
            demo_repo = code_workspace / "demo-repo"
            listed = subprocess.run(
                ["git", "worktree", "list", "--porcelain"], cwd=demo_repo,
                check=True, capture_output=True, text=True).stdout
            for path in paths:
                assert path in listed, f"worktree {path} not in git worktree list:\n{listed}"
            for path in paths:
                assert Path(path).is_dir(), f"worktree dir missing: {path}"
                assert (Path(path) / "greet.py").is_file(), (
                    f"worktree {path} is not a checkout of demo-repo")
            print("PASS check 2: both worktrees listed by git, both check out greet.py")

            # ============ Check 3: crew finishes, results merge =========
            print("CHECK 3: crew finishes and results merge into the coordinator chat")

            def crew_done():
                current = api_get(page, f"/crew/runs/{crew_id}")
                return current if current.get("status") == "done" else None

            crew = wait_until("crew to finish", crew_done, timeout=180)
            assert crew.get("synthesis"), "crew has no merged synthesis"
            assert all(w.get("status") == "done" for w in crew["workers"]), (
                f"not all workers done: {crew['workers']!r}")
            print(f"  synthesis: {crew['synthesis'][:160]!r}")
            run = api_get(page, f"/runs/{crew['coordinator_run_id']}")
            assert run.get("kind") == "crew", f"coordinator run kind: {run.get('kind')!r}"
            contents = [s.get("content", "") for s in run.get("steps", [])]
            assert any(c.startswith("[Worker 1 · Write the farewell helper")
                       for c in contents), (
                f"coordinator transcript lacks the Worker 1 attribution: {contents!r}")
            assert any(c.startswith("[Worker 2 · Add a test for the farewell helper")
                       for c in contents), (
                f"coordinator transcript lacks the Worker 2 attribution: {contents!r}")
            assert any(s.get("kind") == "done" for s in run.get("steps", [])), (
                "coordinator transcript lacks the merged synthesis step")
            print("PASS check 3: merged synthesis + per-worker attributed steps on the coordinator run")

            # ============ Check 4: isolation on disk =====================
            print("CHECK 4: one worker's file edit is invisible to the other tree")
            wt1, wt2 = (Path(p) for p in paths)
            assert (wt1 / "result.md").is_file(), "worker 1 wrote no result.md"
            assert (wt2 / "result.md").is_file(), "worker 2 wrote no result.md"
            assert not (demo_repo / "result.md").exists(), (
                "a worker's result.md leaked into the main checkout")
            (wt1 / "worker1-marker.txt").write_text("worker 1 was here\n", encoding="utf-8")
            assert not (wt2 / "worker1-marker.txt").exists(), (
                "worker 1's marker is visible in worker 2's tree — not isolated")
            assert not (demo_repo / "worker1-marker.txt").exists(), (
                "worker 1's marker leaked into the main checkout")
            status2 = subprocess.run(
                ["git", "status", "--porcelain=v1"], cwd=wt2,
                check=True, capture_output=True, text=True).stdout
            assert "worker1-marker" not in status2
            print("PASS check 4: result.md in each tree only; marker invisible elsewhere")

            # ============ Check 5: UI crew detail shows the merge ========
            print("CHECK 5: UI crew detail shows the coordinator merge + workers")
            page.locator("#runsRefresh").click()
            expect(page.locator(f"[data-crew-open='{crew_id}']")).to_be_visible(timeout=30000)
            page.locator(f"[data-crew-open='{crew_id}']").click()
            detail = page.locator("[data-crew-detail-body]")
            expect(detail).to_be_visible(timeout=30000)
            expect(detail).to_contain_text("Coordinator merge", timeout=30000)
            expect(detail).to_contain_text("Worker 1", timeout=30000)
            expect(detail).to_contain_text("Worker 2", timeout=30000)
            expect(detail).to_contain_text("worktrees/crew-", timeout=30000)
            page.screenshot(path=str(ARTIFACTS / "crew-detail.png"))
            print("PASS check 5: crew detail renders merge + both workers + worktrees")

            # ============ Check 6: line-anchored review note via UI ======
            print("CHECK 6: review note on result.md line 1 is kept via the UI")
            first_form = page.locator("[data-crew-review-form]").first
            expect(first_form).to_be_visible(timeout=30000)
            first_form.locator("[name='comment']").fill(
                "Say which helper this records.")
            page.locator("[data-crew-review]").first.click()
            expect(page.locator("[data-crew-status]")).to_contain_text(
                "1 kept, 0 rejected", timeout=30000)
            expect(detail).to_contain_text("Review notes (1)", timeout=30000)
            page.screenshot(path=str(ARTIFACTS / "crew-reviewed.png"))
            print("PASS check 6: review note kept and shown on the worker")

            assert not page_errors, f"page errors: {page_errors}"
            print("PASS: all P3-16 probe checks passed")
            return 0
        finally:
            browser.close()


if __name__ == "__main__":
    raise SystemExit(main())
