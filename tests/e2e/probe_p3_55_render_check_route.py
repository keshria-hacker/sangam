"""Standalone browser probe for batch P3-55 (render-gate server route).

Drives the P3-55 route end to end in the REAL browser against a fresh
scratch DB (no live keys, no user data):

1. CHECK 1 — generate an HTML artifact via the UI (HTML starter), click
   "Render check" in the artifact editor, and verify the report +
   verdict in the UI: "Render check passed — this page is done", a
   per-width/per-rule table with 30 PASS cells, and the stored record
   surfaced by GET /api/artifacts/{id}. The route response is also
   asserted directly (report table 30 rows, done True).
2. CHECK 2 — plant a violation (via a test artifact carrying five
   violations — broken image, broken shader, below-AA contrast,
   misaligned content column, placeholder text; INVENTED-DATA is
   skipped without ground truth, never guessed): the route must return
   done False + verdict "not-converged" naming the five failing rules,
   and the UI must show "not converged … this page is not done" with
   the failing rules — honestly, never as a pass.

Run:
    .venv-linux/bin/python -u tests/e2e/probe_p3_55_render_check_route.py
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
ARTIFACTS = ROOT / "test-results" / "p3-55-probe"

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

# The planted violation (CHECK 2): the P3-53 planted page. No ground
# truth is supplied to the route, so INVENTED-DATA is skipped (never
# guessed) and the other five rules must fail.
PLANTED_HTML = """<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>Planted</title>
<style>body{font-family:system-ui;margin:0}</style></head>
<body>
<div style="margin-left:16px;margin-right:64px">
<h1>Quarterly report</h1>
<p>Lorem ipsum dolor sit amet.</p>
<p style="color:#999999;background:#ffffff">Grey on white, below AA.</p>
<p>Growth this quarter: <span data-stat>98%</span> of users agree.</p>
<img src="data:image/png;base64,not-a-real-png" alt="hero chart">
<canvas id="gl" width="300" height="150"></canvas>
<script>
  window.__shaderErrors = ["ERROR: 0:3: 'gl_FragColor' : syntax error"];
</script>
</div>
</body></html>"""

PLANTED_RULES = ("EMPTY-VISUAL", "BROKEN-SHADER", "CONTRAST-DROP",
                 "MISALIGNED-COLUMNS", "PLACEHOLDER-TEXT")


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
    page.locator("#authUsername").fill("p355probe")
    page.locator("#authPassword").fill("Probe-Test-Password-123")
    page.locator("#authSubmit").click()
    expect(page.locator("#authOverlay")).to_have_class(
        re.compile("hidden"), timeout=30000)
    expect(page.locator("#messageInput")).to_be_visible(timeout=30000)


def _api_get(page, path):
    return page.evaluate(
        "async (p) => { const {apiGet} = await import('/js/shared/http.js');"
        " return await (await apiGet(p)).json(); }", path)


def _api_post(page, path, data):
    return page.evaluate(
        "async ([p, d]) => { const {apiPost} = await import('/js/shared/http.js');"
        " const r = await apiPost(p, d); return {status: r.status, body: await r.json()}; }",
        [path, data])


def _open_tab(page, tab_id, visible_selector):
    page.evaluate(
        "async (t) => { const {openToolTab} = await import('/js/features/tabs/tabs.js');"
        " openToolTab(t); }", tab_id)
    expect(page.locator(visible_selector)).to_be_visible(timeout=15000)


def _probe(frontend_url, backend_url) -> int:
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            context = browser.new_context(
                viewport={"width": 1280, "height": 900}, service_workers="block")
            page = context.new_page()
            page_errors: list[str] = []
            page.on("pageerror", lambda err: page_errors.append(str(err)))
            page.route(
                "**/*",
                lambda route: (
                    route.continue_()
                    if route.request.url.startswith((frontend_url + "/", backend_url + "/"))
                    else route.abort()
                ),
            )
            context.add_init_script(
                "if (window === window.top) localStorage.setItem('sangam-api-base', "
                f"{json.dumps(backend_url + '/api')});")
            status, _ = _api(
                backend_url, "/api/auth/register",
                {"username": "p355probe", "password": "Probe-Test-Password-123"})
            assert status in (200, 201), f"register failed: {status}"
            page.goto(frontend_url, wait_until="domcontentloaded", timeout=60000)
            _ensure_logged_in(page)

            # ---- CHECK 1: HTML starter via the UI, Render check via the UI
            print("CHECK 1: create an HTML artifact via the UI, run Render check via the UI")
            _open_tab(page, "create.documents", "#createTemplates")
            page.locator(".create-tpl", has_text="HTML starter").click()
            expect(page.locator('[data-test-id="confirm-overlay"]')).to_be_visible(
                timeout=10000)
            page.locator("[data-confirm-ok]").click()
            expect(page.locator(".create-html-frame")).to_be_visible(timeout=30000)
            expect(page.locator("#ceRenderCheck")).to_be_visible(timeout=15000)
            page.locator("#ceRenderCheck").click()
            expect(page.locator("#ceRenderCheckResult")).to_have_text(
                re.compile(r"Render check passed"), timeout=120000)
            result_text = page.locator("#ceRenderCheckResult").inner_text()
            print(f"  UI verdict: {result_text}")
            assert "this page is done" in result_text
            assert "30 PASS" in result_text
            expect(page.locator(".render-check-table td[data-status='PASS']")).to_have_count(30)
            expect(page.locator(".render-check-table td[data-status='FAIL']")).to_have_count(0)

            listed = _api_get(page, "/artifacts?type=html")
            html_items = [a for a in listed.get("artifacts", [])
                          if a.get("type") == "html"]
            assert html_items, f"no HTML artifact listed: {listed}"
            artifact_id = html_items[0]["id"]
            checked = _api_post(page, f"/artifacts/{artifact_id}/render-check", {})
            assert checked["status"] == 200, f"route failed: {checked}"
            body = checked["body"]
            assert body["done"] is True and body["verdict"] == "passed"
            assert body["report"]["counts"] == {"PASS": 30, "WARN": 0, "FAIL": 0}
            assert len(body["report"]["table"]) == 30
            (ARTIFACTS / "render-check-report.json").write_text(
                json.dumps(body["report"], indent=2), encoding="utf-8")
            detail = _api_get(page, f"/artifacts/{artifact_id}")
            assert detail.get("render_check", {}).get("verdict") == "passed"
            assert detail["render_check"]["done"] is True
            print("  route + stored record agree: passed / done")

            # Back to the list so CHECK 2's editor is the only one in the DOM.
            page.locator("#ceBack").click()
            expect(page.locator("#createTemplates")).to_be_visible(timeout=15000)

            # ---- CHECK 2: planted violation — the gate must block "done"
            print("CHECK 2: planted violation — route blocks done, UI shows not-converged honestly")
            created = page.evaluate(
                "async (html) => { const {apiPost} = await import('/js/shared/http.js');"
                " return await (await apiPost('/artifacts', {title: 'P3-55 planted',"
                " type: 'html', content: html})).json(); }", PLANTED_HTML)
            assert created.get("id"), f"planted artifact create failed: {created}"
            planted_id = created["id"]
            planted = _api_post(page, f"/artifacts/{planted_id}/render-check", {})
            assert planted["status"] == 200, f"route failed: {planted}"
            pbody = planted["body"]
            print(f"  route: done={pbody['done']} verdict={pbody['verdict']} "
                  f"rounds={pbody['rounds']} failing={pbody['failing_rules']}")
            assert pbody["done"] is False
            assert pbody["verdict"] == "not-converged"
            assert sorted(pbody["failing_rules"]) == sorted(PLANTED_RULES)
            assert "INVENTED-DATA" not in pbody["failing_rules"]  # skipped, never guessed
            assert any("INVENTED-DATA" in s for s in pbody["report"]["skipped"])
            assert pbody["report"]["counts"]["FAIL"] == 25  # 5 rules x 5 widths

            page.evaluate(
                "async (id) => { const {openArtifactWorkspace} = await import('/js/features/tabs/tabs.js');"
                " openArtifactWorkspace(id); }", planted_id)
            expect(page.locator("#ceRenderCheck")).to_be_visible(timeout=15000)
            page.locator("#ceRenderCheck").click()
            expect(page.locator("#ceRenderCheckResult")).to_have_text(
                re.compile(r"not converged", re.I), timeout=120000)
            planted_text = page.locator("#ceRenderCheckResult").inner_text()
            print(f"  UI verdict: {planted_text}")
            assert "this page is not done" in planted_text
            assert "passed" not in planted_text.lower()
            for rule in PLANTED_RULES:
                assert rule in planted_text, f"{rule} missing from UI verdict"
            expect(page.locator(".render-check-table td[data-status='FAIL']")).to_have_count(25)
            detail = _api_get(page, f"/artifacts/{planted_id}")
            assert detail.get("render_check", {}).get("verdict") == "not-converged"
            assert detail["render_check"]["done"] is False
            if page_errors:
                print(f"  (note: {len(page_errors)} page error(s) on the app page)")
            print("PROBE OK: render-gate route + finish-path block + honest UI verified")
            return 0
        finally:
            browser.close()


def main() -> int:
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="sangam-p355-") as temporary:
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
        backend_cwd = snapshot / "backend-cwd"
        backend_cwd.mkdir()
        env = {k: v for k, v in os.environ.items() if k.upper() in {
            "PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "USERPROFILE",
            "APPDATA", "LOCALAPPDATA", "HOME"}}
        env.update(
            TEST_MODE="1", SANGAM_MOCK_PROVIDER="1", PYTHONUNBUFFERED="1",
            PYTHONPATH=str(snapshot / "mainfiles"),
            MASTER_KEY=Fernet.generate_key().decode(),
            DATABASE_URL=f"sqlite+aiosqlite:///{snapshot / 'probe.db'}",
            ALLOWED_ORIGINS=json.dumps([frontend_url, frontend_alias]),
            FEATURE_MCP="false", FEATURE_LEARNING="true",
            OLLAMA_AUTO_START="false",
            VOICE_TTS_ENGINE="none", VOICE_STT_ENGINE="none",
            IMAGE_GEN_ENGINE="none",
            WORKSPACE_ROOT=str(code_workspace))
        backend = Backend(port, env, backend_cwd)
        try:
            backend.start("backend.log")
            return _probe(frontend_url, backend_url)
        finally:
            backend.stop()
            frontend.shutdown()
            frontend.server_close()


if __name__ == "__main__":
    raise SystemExit(main())
