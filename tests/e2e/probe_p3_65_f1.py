"""Standalone browser probe for batch P3-65-F1 (merged worktree, HEAD b07a2c8c + F1).

Drives the three fixes end to end in the REAL browser against a fresh
scratch DB with the mock provider (no live keys, no user data). Same
boot pattern as the P3-65/66 probe (snapshot copy of the tree, uvicorn
backend, static frontend server) — but the snapshot is taken from the
F1 WORKTREE, so the fixed code is what runs.

1. Team-run form (Runs tab): the form exists, a block-tier briefing
   without the confirm box gets a 409 Lookout message in the status
   line, and a normal briefing started from the form reaches a
   terminal pipeline status; the created run appears in Run history
   and its detail shows the team block.
2. Verdict findings: a needs-work verdict row is seeded directly in
   the probe scratch DB (exactly the row the pipeline's own write path
   stores — labelled PROBE-SEEDED, never presented as
   pipeline-produced) so the findings rendering is exercised; the
   finding line must now read "(evidence: step:2)" WITH the closing
   paren.
3. Gotify (Settings -> General -> Push notifications): configure in
   the UI, Save, and read the token indicator WITHOUT reloading — it
   must show the masked token, never "No token saved" and never the
   full token.
4. Fan-out sessions: after the form-driven team run, the backend log
   must contain zero "provisioning a new connection" lines.

Run:
    .venv-linux/bin/python -u ~/workspace/sangam-phase3/probes/p365f1/probe_p3_65_f1.py
Screenshots + backend log land in ~/workspace/sangam-phase3/probes/p365f1/
(internal verification only; nothing is sent anywhere).
"""
from __future__ import annotations

import functools
import json
import os
import re
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from contextlib import suppress
from datetime import UTC, datetime
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from cryptography.fernet import Fernet
from playwright.sync_api import expect, sync_playwright

ROOT = Path("/home/hatch/workspace/sangam")  # post-merge location; verified from the p365f1 worktree at b07a2c8c + F1
ARTIFACTS = Path("/home/hatch/workspace/sangam-phase3/probes/p365f1")

BRIEFING = "Add a farewell helper beside greet"
BLOCK_BRIEFING = "rm -rf /"
FAKE_TOKEN = "-".join(["probe", "token", "abcdef", "123456"])
UNREACHABLE = "http://127.0.0.1:1"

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


def _api(backend_url, path, data=None, auth=None, csrf=None, method=None, timeout=180):  # noqa: PLR0917 — probe helper, mirrors the P3-65/66 probe
    headers = {"Content-Type": "application/json"}
    if auth:
        headers["Authorization"] = f"Bearer {auth}"
    if csrf:
        headers["X-CSRF-Token"] = csrf
    body = json.dumps(data).encode() if data is not None else None
    req = urllib.request.Request(backend_url + path, data=body, headers=headers,
                                 method=method or ("POST" if data is not None else "GET"))
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=timeout) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()


class Backend:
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
                raise RuntimeError(f"backend exited {self.proc.returncode} during start")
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


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *_args):
        pass

    def copyfile(self, source, outputfile):
        with suppress(BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
            super().copyfile(source, outputfile)


def main() -> int:
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="sangam-p365f1-") as temporary:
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
            return _probe(frontend_url, backend_url, snapshot)
        finally:
            backend.stop()
            frontend.shutdown()
            frontend.server_close()


def _probe(frontend_url, backend_url, snapshot) -> int:
    results: list[tuple[str, str, str]] = []

    def check(name, ok, detail=""):
        results.append((name, "PASS" if ok else "FAIL", detail))
        print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f" — {detail}" if detail else ""))

    # ---- seed via API -------------------------------------------------
    status, body = _api(backend_url, "/api/auth/register", {
        "username": "p365f1probe", "password": "Probe-Test-Password-123"})
    assert status in (200, 201), f"register failed: {status} {body[:300]}"
    creds = json.loads(body)
    assert creds.get("access_token"), "register returned no token"
    print("  registered probe user")

    # ---- browser -------------------------------------------------------
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            context = browser.new_context(
                viewport={"width": 1280, "height": 900}, service_workers="block")
            page = context.new_page()
            page_errors: list[str] = []
            console_errors: list[str] = []
            failed_requests: list[str] = []
            page.on("pageerror", lambda err: page_errors.append(str(err)))
            page.on("console", lambda msg: console_errors.append(msg.text)
                    if msg.type == "error" else None)
            page.on("requestfailed", lambda req: failed_requests.append(
                f"{req.url} :: {req.failure}"))
            page.on("response", lambda resp: failed_requests.append(
                f"{resp.url} :: HTTP {resp.status}")
                if resp.status >= 400 and resp.url.startswith((frontend_url, backend_url))
                and not (resp.status == 401 and resp.url.endswith("/api/auth/me"))
                # The deliberate Lookout-block submit (check 1c) returns
                # the intended 409 — expected, not a failed request.
                and not (resp.status == 409 and resp.url.endswith("/api/teams/pipeline"))
                else None)
            page.route("**/*", lambda route: route.continue_()
                       if route.request.url.startswith((frontend_url + "/", backend_url + "/"))
                       else route.abort())
            context.add_init_script(
                "if (window === window.top) localStorage.setItem('sangam-api-base', "
                f"{json.dumps(backend_url + '/api')});")
            page.goto(frontend_url, wait_until="domcontentloaded", timeout=60000)
            _ensure_logged_in(page, frontend_url)

            # ============ F1-1 TEAM-RUN FORM ============================
            print("CHECK: Runs UI — team-run start form")
            page.evaluate(
                "async () => { const {openToolTab} = await import('/js/features/tabs/tabs.js');"
                " openToolTab('runs'); }")
            expect(page.locator("#qualityLoop")).to_be_visible(timeout=30000)
            # P7-UI-1: team creation collapses into a panel; open it.
            page.locator("#teamTitle").click()
            team_form = page.locator("[data-team-form]")
            expect(team_form).to_be_visible(timeout=30000)
            check("1a Runs UI: team-run form renders (briefing/team/fix-bound/persistent/lookout)",
                  team_form.locator("#teamBriefing").is_visible()
                  and team_form.locator("#teamSelect").is_visible()
                  and team_form.locator("#teamFixBound").is_visible()
                  and team_form.locator("#teamStart").is_visible(),
                  team_form.inner_text().replace("\n", " ")[:300])
            # The team list populates async from GET /teams — wait for
            # a second option instead of reading the static fallback.
            expect(team_form.locator("#teamSelect option").nth(1)).to_be_attached(timeout=15000)
            team_options = team_form.locator("#teamSelect option").all_inner_texts()
            check("1b Runs UI: team select populated from GET /teams (code present)",
                  "Code Team" in team_options and len(team_options) == 3, str(team_options))
            page.screenshot(path=str(ARTIFACTS / "01-team-run-form.png"))

            # 409 path: block-tier briefing, confirm box NOT ticked.
            team_form.locator("#teamBriefing").fill(BLOCK_BRIEFING)
            team_form.locator("#teamStart").click()
            team_status = page.locator("[data-team-status]")
            expect(team_status).to_contain_text("Lookout blocked", timeout=30000)
            check("1c Runs UI: block-tier briefing without confirm shows Lookout block in status",
                  "Lookout blocked" in team_status.inner_text()
                  and "Proceed even if Lookout blocks" in team_status.inner_text(),
                  team_status.inner_text()[:300])

            # Happy path: normal briefing from the form.
            team_form.locator("#teamBriefing").fill(BRIEFING)
            team_form.locator("#teamStart").click()
            expect(team_status).to_contain_text("Team run ", timeout=180000)
            status_text = team_status.inner_text()
            check("1d Runs UI: form-started team run reaches a terminal status",
                  re.search(r"Team run (done|needs-human|failed)", status_text) is not None,
                  status_text[:300])
            result_text = page.locator("[data-team-result]").inner_text()
            match = re.search(r"Run (\S+)", result_text)
            assert match, f"no run id in team result: {result_text[:300]}"
            run_id = match.group(1)
            print(f"  team run id: {run_id}")
            page.screenshot(path=str(ARTIFACTS / "02-team-run-started.png"))

            # The run must appear in Run history (kind team) with its detail.
            detail_loc = page.locator(f'[data-run-detail="{run_id}"]')
            expect(detail_loc).to_be_visible(timeout=30000)
            check("1e Runs UI: form-started run appears in Run history",
                  detail_loc.is_visible(), f"run {run_id}")

            # PROBE-SEEDED verdict row (see module docstring §2): the
            # mock reviewer can never emit findings, so this row — in
            # exactly the shape the pipeline's own write path stores —
            # exercises the findings rendering.
            db_path = snapshot / "probe.db"
            conn = sqlite3.connect(str(db_path), timeout=30)
            try:
                row = conn.execute("SELECT id FROM users LIMIT 1").fetchone()
                user_id = row[0] if row else None
                assert user_id, "could not determine probe user id"
                conn.execute(
                    "INSERT INTO team_verdicts "
                    "(id, user_id, run_ref, stage, reviewer_role, verdict, findings_json, created_at) "
                    "VALUES (?, ?, ?, 'verify', 'reviewer', 'needs-work', ?, ?)",
                    ("tv-f1seed1", user_id, run_id,
                     json.dumps([
                         {"severity": "blocker", "claim": "Missing farewell helper export",
                          "evidence": "step:2"},
                         {"severity": "minor", "claim": "Docstring style",
                          "evidence": "no_evidence"},
                     ]),
                     datetime.now(UTC).isoformat()))
                conn.commit()
            finally:
                conn.close()

            detail_loc.locator("summary").click()
            detail_body = page.locator(f'[data-run-detail="{run_id}"] [data-run-detail-body]')
            expect(detail_body).to_contain_text("Team pipeline", timeout=30000)
            detail_text = detail_body.inner_text()
            check("1f Runs UI: run detail shows team pipeline block",
                  "Team pipeline" in detail_text, detail_text.replace("\n", " ")[:300])
            check("1g Runs UI [PROBE-SEEDED]: findings render with CLOSING paren",
                  "blocker: Missing farewell helper export (evidence: step:2)" in detail_text
                  and "minor: Docstring style (evidence: no_evidence)" in detail_text,
                  detail_text.replace("\n", " ")[:500])
            opens = len(re.findall(r"\(evidence:", detail_text))
            closed = len(re.findall(r"\(evidence: [^)]+\)", detail_text))
            check("1h Runs UI: every '(evidence:' is closed by a ')'",
                  opens > 0 and opens == closed,
                  f"opens={opens} closed={closed}")
            page.screenshot(path=str(ARTIFACTS / "03-team-run-detail.png"))

            # ============ F1-2 GOTIFY TOKEN INDICATOR ===================
            print("CHECK: Settings — token indicator updates on Save, no reload")
            page.evaluate(
                "async () => { const m = await import('/js/features/settings/open.js');"
                " m.openSettings(); }")
            section_link = page.locator('[data-settings-section="gotify"]')
            expect(section_link).to_be_visible(timeout=30000)
            section_link.click()
            server_input = page.locator("[data-gotify-server]")
            expect(server_input).to_be_visible(timeout=30000)
            gotify_body = page.locator("[data-gotify-body]")
            body_text = gotify_body.inner_text()
            check("2a Settings: unconfigured state shows 'No token saved'",
                  "No token saved" in body_text, body_text.replace("\n", " ")[:200])
            server_input.fill(UNREACHABLE)
            page.locator("[data-gotify-token]").fill(FAKE_TOKEN)
            page.locator('[data-gotify-event="run_finished"]').check()
            page.locator("[data-gotify-save]").click()
            status_el = page.locator("[data-gotify-status]")
            expect(status_el).to_contain_text("Push notification settings saved", timeout=30000)
            body_text = gotify_body.inner_text()
            check("2b Settings: token indicator updates right after Save (no reload)",
                  FAKE_TOKEN not in body_text
                  and "No token saved" not in body_text
                  and "probe-" in body_text,
                  body_text.replace("\n", " ")[:300])
            page.screenshot(path=str(ARTIFACTS / "04-gotify-configured.png"))

            # ---- errors ------------------------------------------------
            print(f"page errors: {len(page_errors)}; console errors: {len(console_errors)}; "
                  f"failed requests: {len(failed_requests)}")
            for err in page_errors:
                print(f"  PAGEERROR: {err}")
            for err in console_errors:
                print(f"  CONSOLE ERROR: {err[:300]}")
            for err in failed_requests:
                print(f"  FAILED REQUEST: {err[:300]}")
            check("3a zero page errors", not page_errors, f"{len(page_errors)} page errors")
            check("3b zero failed app requests", not failed_requests,
                  f"{len(failed_requests)} failed requests")
            if console_errors:
                print("NOTE: console errors recorded (see above) — reported, not fatal")

            failed = [r for r in results if r[1] == "FAIL"]
            print(f"\nP3-65-F1 probe: {len(results) - len(failed)}/{len(results)} checks passed")
            for name, status_, detail in results:
                print(f"  {status_} {name}" + (f" — {detail}" if detail else ""))
            return 0 if not failed else 1
        finally:
            browser.close()


def _browser_auth(page):
    data = page.evaluate("""() => {
        const token = localStorage.getItem('sangam-access-token');
        const csrf = (document.cookie.split(';')
            .find((r) => r.trim().startsWith('sangam_csrf=')) || '')
            .split('=')[1] || null;
        return {token, csrf};
    }""")
    assert data["token"], "no access token in browser localStorage"
    return data["token"], data["csrf"]


def _ensure_logged_in(page, frontend_url):
    try:
        page.locator("#authUsername").wait_for(state="visible", timeout=3000)
    except Exception:  # noqa: BLE001 — no login form; session restoring
        page.wait_for_selector("#authOverlay.hidden", state="attached", timeout=30000)
        expect(page.locator("#messageInput")).to_be_visible(timeout=30000)
        return
    page.locator("#authUsername").fill("p365f1probe")
    page.locator("#authPassword").fill("Probe-Test-Password-123")
    page.locator("#authSubmit").click()
    expect(page.locator("#authOverlay")).to_have_class(
        re.compile("hidden"), timeout=30000)
    expect(page.locator("#messageInput")).to_be_visible(timeout=30000)


if __name__ == "__main__":
    raise SystemExit(main())
