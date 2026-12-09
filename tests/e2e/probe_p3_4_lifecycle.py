"""Standalone browser probe for batch P3-4 (agent-run lifecycle).

Drives a REAL lifecycle run end to end in the browser against a fresh
scratch DB with the mock provider (no live keys, no user data):

1. isolated source snapshot + fresh sqlite DB + mock provider;
2. UI login, open the Code Agent tab, tick "Guided run lifecycle",
   run a task that reads an existing file;
3. wait for the run to finish, then open the Runs tab and the run's
   Details: assert every lifecycle stage appears with its output and
   the cost/reuse band renders.

Run:
    .venv-linux/bin/python -u tests/e2e/probe_p3_4_lifecycle.py
Screenshots + backend log land in test-results/p3-4-probe/ (internal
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
ARTIFACTS = ROOT / "test-results" / "p3-4-probe"

TASK = ("Read file greet.py and use the existing greeting helper to "
        "add a farewell helper beside it.")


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


def main() -> int:
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="sangam-p34-") as temporary:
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
        backend = None
        try:
            with (ARTIFACTS / "backend.log").open("w", encoding="utf-8") as log:
                boot = "\n".join([
                    "import faulthandler; faulthandler.enable()",
                    "from unittest.mock import AsyncMock",
                    "import backend.providers.ollama as local_provider",
                    "local_provider.OllamaProvider.list_models = AsyncMock(return_value=[])",
                    "from backend import providers",
                    "providers.fetch_ollama_models = AsyncMock(return_value=[])",
                    "from backend.providers import model_discovery",
                    "model_discovery._ollama_reachable = AsyncMock(return_value=False)",
                    "from backend.providers import mock_provider",
                    "orig = mock_provider.mock_model_info",
                    "def _mock_info():",
                    "    m = orig(); m.capabilities.tools = True; return m",
                    "mock_provider.mock_model_info = _mock_info",
                    f"import uvicorn; uvicorn.run('backend.main:app', host='127.0.0.1', port={port})",
                ])
                backend = subprocess.Popen(
                    [sys.executable, "-u", "-c", boot], cwd=backend_cwd,
                    env=env, stdout=log, stderr=subprocess.STDOUT)
                deadline = time.monotonic() + 120
                opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
                while time.monotonic() < deadline:
                    if backend.poll() is not None:
                        print(f"FAIL: backend exited {backend.returncode}; see {ARTIFACTS / 'backend.log'}")
                        return 1
                    try:
                        with opener.open(backend_url + "/api/health", timeout=1) as resp:
                            if resp.status == 200:
                                break
                    except (OSError, urllib.error.URLError):
                        time.sleep(0.5)
                else:
                    print("FAIL: backend startup timed out; see backend.log")
                    return 1
                return _probe(frontend_url, backend_url)
        finally:
            if backend is not None and backend.poll() is None:
                backend.terminate()
                try:
                    backend.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    backend.kill()
                    backend.wait(timeout=10)
            frontend.shutdown()
            frontend.server_close()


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
            status, _ = _api(backend_url, "/api/auth/register", {
                "username": "p34probe", "password": "Probe-Test-Password-123"})
            assert status in (200, 201), f"register failed: {status}"
            page.goto(frontend_url, wait_until="domcontentloaded", timeout=60000)
            page.locator("#authUsername").fill("p34probe")
            page.locator("#authPassword").fill("Probe-Test-Password-123")
            page.locator("#authSubmit").click()
            expect(page.locator("#authOverlay")).to_have_class(
                re.compile("hidden"), timeout=30000)
            expect(page.locator("#messageInput")).to_be_visible()

            # --- Code Agent tab: lifecycle checkbox + run ----------------
            page.evaluate("async () => { const {openToolTab} = await import('/js/features/tabs/tabs.js'); openToolTab('work.code'); }")
            expect(page.locator("#caTask")).to_be_visible(timeout=15000)
            lifecycle = page.locator("#caLifecycle")
            expect(lifecycle).to_be_visible()
            assert page.locator("#caMode").input_value() == "build"
            page.locator("#caTask").fill(TASK)
            lifecycle.check()
            page.locator("#caRun").click()
            # The lifecycle runs 7 stages; the mock answers each turn in
            # ~1-2 calls. Wait for the Done phase, then for the log to
            # carry a stage line per stage.
            expect(page.locator("[data-ca-phase]")).to_have_text("Done", timeout=180000)
            # NOTE: each step renders an outer div (class "rl-step
            # rl-<kind>") containing an inner div (class "rl-<kind>"
            # for stage/done) — count outer divs only, or every step
            # counts twice.
            stage_lines = page.locator(".rl-step.rl-stage")
            texts = stage_lines.all_text_contents()
            print(f"DEBUG: {len(texts)} stage lines; "
                  f"#caRun={page.locator('#caRun').count()} "
                  f".ca-log={page.locator('.ca-log').count()} "
                  f".rl-step={page.locator('.rl-step').count()} "
                  f".rl-step.rl-done={page.locator('.rl-step.rl-done').count()} "
                  f".rl-tool={page.locator('.rl-tool').count()}")
            # Durable record first: how many stage steps did the server
            # actually store? (Distinguishes server duplication from a
            # client double-render.)
            run = None
            for _ in range(60):
                runs = page.evaluate(
                    "async () => { const {apiGet} = await import('/js/shared/http.js');"
                    " return await (await apiGet('/runs?limit=5')).json(); }")
                if runs.get("runs"):
                    run = runs["runs"][0]
                    break
                time.sleep(0.5)
            assert run, "no runs in history after the lifecycle run"
            detail = page.evaluate(
                "async (id) => { const {apiGet} = await import('/js/shared/http.js');"
                " return await (await apiGet(`/runs/${id}`)).json(); }", run["id"])
            stored = [s for s in detail.get("steps", []) if s.get("kind") == "stage"]
            print(f"DEBUG: stored stage steps in durable run: {len(stored)}; "
                  f"all steps={len(detail.get('steps', []))}; band={detail.get('band')}")
            expect(stage_lines).to_have_count(14, timeout=30000)  # 7 started + 7 done
            stage_text = "\n".join(stage_lines.all_text_contents())
            for stage in ["clarify", "design", "plan", "build", "test", "review", "finish"]:
                assert stage in stage_text.lower(), f"stage {stage} missing from code-agent log"
            page.screenshot(path=str(ARTIFACTS / "code-agent-lifecycle.png"))

            # --- Runs tab: history detail shows stages + band ----------
            assert run["title"].startswith("Lifecycle:"), run["title"]
            run_id = run["id"]
            page.evaluate("async () => { const {openToolTab} = await import('/js/features/tabs/tabs.js'); openToolTab('work.activity'); }")
            expect(page.locator("#runHistory")).to_be_visible(timeout=15000)
            row = page.locator(f"[data-run-detail='{run_id}']")
            expect(row).to_be_visible(timeout=30000)
            row.locator("summary").click()
            body = row.locator("[data-run-detail-body]")
            expect(body).to_contain_text("Run lifecycle", timeout=30000)
            detail_text = body.inner_text()
            for stage in ["clarify", "design", "plan", "build", "test", "review", "finish"]:
                assert stage in detail_text, f"stage {stage} missing from run detail"
            assert "Cost/reuse:" in detail_text, "band line missing from run detail"
            assert "reuse-seeking calls" in detail_text
            page.screenshot(path=str(ARTIFACTS / "runs-lifecycle-detail.png"))
            print("PASS: lifecycle run completed in the browser; all 7 stages "
                  "render in the Code Agent log and in Runs history detail "
                  "with the cost/reuse band")
            assert not page_errors, f"page errors: {page_errors}"
            return 0
        finally:
            browser.close()


if __name__ == "__main__":
    raise SystemExit(main())
