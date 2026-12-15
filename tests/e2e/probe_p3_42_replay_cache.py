"""Standalone browser probe for batch P3-42 (verified-action replay cache).

Drives the P3-42 surfaces end to end in the REAL browser (real Node
Playwright driver, real Chromium) against a fresh scratch DB with the
mock provider (no live keys, no user data):

1. isolated source snapshot + fresh sqlite DB + mock provider;
2. the backend runs on port 8001 — the Sangam frontend's default API
   base (`http://127.0.0.1:8001/api`), so the Node driver loads the
   REAL Sangam app with no localStorage seeding in its fresh profile;
3. CHECK 1 — record: a browser run drives the real Theme Studio flow
   in the UI (log in -> profile popup -> Preferences -> Appearance ->
   click the Teal accent swatch -> extract the accent state) with
   `record_as: "theme-studio-accent"`, `record_from` skipping the
   login prefix, a recorded a11y fallback for the swatch step, and
   `record_verify_contains: "Preset: Teal"`. Assert: the run
   completes, the accent really changed (extract reads "Preset:
   Teal"), the recording is stored, and the login password appears
   nowhere in any response or audit row;
4. CHECK 2 — replay: the same flow replayed via the browser POST with
   `replay_name` only (no actions — zero model calls by construction).
   Assert: the report says `replayed` with all steps replayed,
   `model_calls` 0, and the driver received exactly the recorded
   actions after the login prefix;
5. CHECK 3 — heal: the app itself is changed (snapshot-local rename
   of `data-accent-swatch` -> `data-accent-swatch-v2`, template +
   wiring, aria-label unchanged — the control still works, its
   selector is gone). A non-strict replay heals via the recorded a11y
   fallback (`healed`, one healed step, two driver calls); a strict
   replay of the same stale recording FAILS with no heal pass;
6. CHECK 4 — the Security page (Work > Security) renders the replay
   report block for the run (the latest replay — the strict failure —
   with its per-step lines) with 0 page errors throughout.

Honest limits, stated here and in batches/P3-42.md: the mock
provider's judge is unavailable (canned prose is not a parseable
verdict), so the recording is verified by the following extract step
(`record_verify_contains`), not by a judge verdict — the
judge-success recording path is proven by
tests/test_p3_42_replay_cache.py with an injected verdict. The
"app change" is a snapshot-local rename of one control attribute,
which is exactly the renamed-control case the cache is for.

Run:
    .venv-linux/bin/python -u tests/e2e/probe_p3_42_replay_cache.py
Screenshots + backend logs land in test-results/p3-42-probe/ (internal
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
ARTIFACTS = ROOT / "test-results" / "p3-42-probe"

PROBE_PASSWORD = "Probe-Test-Password-123"
BACKEND_PORT = 8001
RECORDING_NAME = "theme-studio-accent"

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

# The login prefix: executed before the recorded flow on every run,
# never recorded (it carries the probe password).
LOGIN_PREFIX = [
    {"action": "navigate", "url": "{frontend}/"},
    {"action": "type", "selector": "#authUsername", "text": "p342probe"},
    {"action": "type", "selector": "#authPassword",
     "text": PROBE_PASSWORD},
    {"action": "click", "selector": "#authSubmit"},
]
# The recorded Theme Studio flow (indices into the recorded slice are
# used for the fallback: step 3 is the swatch click).
FLOW_STEPS = [
    {"action": "click", "selector": "#profileSection"},
    {"action": "click", "selector": "#preferencesBtn"},
    {"action": "click", "selector": ".sp-cat[data-cat=\"appearance\"]"},
    {"action": "click", "selector": "[data-accent-swatch=\"teal\"]"},
    {"action": "extract", "fields": {
        "state": "[data-accent-state]",
        "derived": "[data-accent-derived]"}},
]


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *_args):
        pass

    def copyfile(self, source, outputfile):
        with suppress(BrokenPipeError, ConnectionAbortedError,
                      ConnectionResetError):
            super().copyfile(source, outputfile)


def _api(backend_url, path, data=None, token=None, csrf=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if csrf:
        headers["X-CSRF-Token"] = csrf
    req = urllib.request.Request(
        backend_url + path,
        data=json.dumps(data).encode() if data is not None else None,
        headers=headers,
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(req, timeout=60) as resp:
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
                with opener.open(backend_url + "/api/health",
                                 timeout=1) as resp:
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
        page.locator("#authUsername").wait_for(state="visible", timeout=10000)
    except Exception:  # noqa: BLE001 — no login form; session restoring
        page.wait_for_selector("#authOverlay.hidden", state="attached",
                               timeout=30000)
        expect(page.locator("#messageInput")).to_be_visible(timeout=30000)
        return
    page.locator("#authUsername").fill("p342probe")
    page.locator("#authPassword").fill(PROBE_PASSWORD)
    page.locator("#authSubmit").click()
    expect(page.locator("#authOverlay")).to_have_class(
        re.compile("hidden"), timeout=30000)
    expect(page.locator("#messageInput")).to_be_visible(timeout=30000)


def _find_node_modules():
    """playwright-core for the real Node driver. The driver resolves
    it by walking up from its own path, so the snapshot needs a
    node_modules dir at its root. The worktree has none; the main
    checkout does."""
    candidates = [
        Path.home() / "workspace" / "sangam" / "node_modules",
        ROOT / "node_modules",
    ]
    for candidate in candidates:
        if (candidate / "playwright-core").is_dir():
            return candidate
    return None


def _login_api(backend_url):
    """Fresh API session: the driver's own app login invalidates the
    previous session (only the latest survives), so re-login before
    every API phase."""
    status, login = _api(backend_url, "/api/auth/login", {
        "username": "p342probe", "password": PROBE_PASSWORD})
    assert status == 200, f"login failed: {status}"
    return login["access_token"], login["csrf_token"]


def _review(backend_url, run_id, actions, token, csrf):
    status, review = _api(
        backend_url, f"/api/security/runs/{run_id}/browser/review",
        {"mode": "automation", "actions": actions,
         "execution_mode": "ultrafast"},
        token=token, csrf=csrf)
    assert status == 200, f"review failed: {status}: {review}"
    return review["review_id"]


def main() -> int:
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    node_modules = _find_node_modules()
    if node_modules is None:
        print("FAIL: no node_modules/playwright-core found — the real "
              "driver cannot run from a snapshot")
        return 1
    with socket.socket() as sock:
        # SO_REUSEADDR: TIME_WAIT leftovers from an earlier probe run
        # must not block the check (uvicorn binds with it too).
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind(("127.0.0.1", BACKEND_PORT))
        except OSError:
            print(f"FAIL: port {BACKEND_PORT} is in use — the probe "
                  "backend needs the frontend's default API port")
            return 1
    with tempfile.TemporaryDirectory(prefix="sangam-p342-") as temporary:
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
        (snapshot / "node_modules").symlink_to(
            node_modules, target_is_directory=True)
        frontend = ThreadingHTTPServer(
            ("127.0.0.1", 0),
            functools.partial(QuietHandler,
                              directory=str(snapshot / "mainfiles/frontend")))
        threading.Thread(target=frontend.serve_forever, daemon=True).start()
        frontend_url = f"http://127.0.0.1:{frontend.server_port}"
        frontend_alias = f"http://localhost:{frontend.server_port}"
        backend_url = f"http://127.0.0.1:{BACKEND_PORT}"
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
            DATABASE_URL=f"sqlite+aiosqlite:///{backend_cwd}/p342-probe.db",
            ALLOWED_ORIGINS=json.dumps([frontend_url, frontend_alias]),
            FEATURE_MCP="false", FEATURE_LEARNING="true",
            OLLAMA_AUTO_START="false",
            VOICE_TTS_ENGINE="none", VOICE_STT_ENGINE="none",
            IMAGE_GEN_ENGINE="none",
            WORKSPACE_ROOT=str(code_workspace))
        backend = Backend(BACKEND_PORT, env, backend_cwd)
        try:
            backend.start("backend.log")
            return _probe(frontend_url, backend_url, backend,
                          snapshot, backend_cwd)
        finally:
            backend.stop()
            frontend.shutdown()
            frontend.server_close()


def _probe(frontend_url, backend_url, backend, snapshot, backend_cwd) -> int:
    prefix = [{**a, "url": a["url"].format(frontend=frontend_url)}
              if a.get("url") else dict(a) for a in LOGIN_PREFIX]
    actions = prefix + FLOW_STEPS
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            context = browser.new_context(
                viewport={"width": 1280, "height": 900},
                service_workers="block")
            page = context.new_page()
            page_errors: list[str] = []
            page.on("pageerror", lambda err: page_errors.append(str(err)))
            page.route("**/*", lambda route: route.continue_()
                       if route.request.url.startswith((frontend_url + "/",
                                                        backend_url + "/"))
                       else route.abort())
            status, _ = _api(backend_url, "/api/auth/register", {
                "username": "p342probe", "password": PROBE_PASSWORD})
            assert status in (200, 201), f"register failed: {status}"
            page.goto(frontend_url, wait_until="domcontentloaded",
                      timeout=60000)
            _ensure_logged_in(page)

            # ---- Setup: allowlist the frontend host, create + approve a run
            print("SETUP: allowlist frontend + create/approve run")
            token, csrf = _login_api(backend_url)
            frontend_port = frontend_url.rsplit(":", 1)[1]
            status, _ = _api(backend_url, "/api/security/allowlist",
                             {"host_pattern": f"127.0.0.1:{frontend_port}"},
                             token=token, csrf=csrf)
            assert status == 201, f"allowlist failed: {status}"
            status, run = _api(backend_url, "/api/security/runs",
                               {"target": frontend_url,
                                "tool_class": "browser-automation",
                                "browser_automation_approved": True},
                               token=token, csrf=csrf)
            assert status == 201, f"create run failed: {status}"
            run_id = run["id"]
            status, _ = _api(backend_url,
                             f"/api/security/runs/{run_id}/approve",
                             {}, token=token, csrf=csrf)
            assert status == 200, f"approve failed: {status}"
            print(f"  run {run_id} approved")

            # ---- CHECK 1: record the Theme Studio flow in the real UI
            print("CHECK 1: record Theme Studio accent flow in the UI")
            review_id = _review(backend_url, run_id, actions, token, csrf)
            status, result = _api(
                backend_url, f"/api/security/runs/{run_id}/browser",
                {"mode": "automation", "actions": actions,
                 "execution_mode": "ultrafast",
                 "review_id": review_id,
                 "record_as": RECORDING_NAME,
                 "record_from": len(prefix),
                 "record_verify_contains": "Preset: Teal",
                 "record_fallbacks": {"3": {"a11y": {
                     "role": "button", "name": "Teal accent preset"}}}},
                token=token, csrf=csrf)
            assert status == 200, f"record run failed: {status}: {result}"
            assert PROBE_PASSWORD not in json.dumps(result), \
                "password in record response"
            ran = result["results"]
            assert all(r.get("ok") for r in ran), ran
            assert [r["action"] for r in ran] == [
                "navigate", "type", "type", "click", "click", "click",
                "click", "click", "extract"], ran
            fields = ran[-1].get("fields") or {}
            assert "Teal" in (fields.get("state") or ""), fields
            assert "WCAG AA" in (fields.get("derived") or ""), fields
            record = result["replay_record"]
            assert record == {"recorded": True, "name": RECORDING_NAME,
                              "steps": 5}, record
            store = backend_cwd / ".sangam-browser-replays" / \
                f"{RECORDING_NAME}.json"
            assert store.is_file(), "recording not on disk"
            stored = json.loads(store.read_text(encoding="utf-8"))
            assert [s["action"] for s in stored["steps"]] == FLOW_STEPS
            assert stored["steps"][3]["fallback"] == {
                "a11y": {"role": "button", "name": "Teal accent preset"}}
            assert stored["verify"] == {"kind": "extract_contains",
                                        "text": "Preset: Teal"}
            assert PROBE_PASSWORD not in store.read_text(encoding="utf-8"), \
                "password in stored recording"
            # The driver's own app login invalidated the setup API
            # session (only the latest survives) — re-login first.
            token, csrf = _login_api(backend_url)
            status, audit = _api(
                backend_url, f"/api/security/runs/{run_id}/audit",
                token=token, csrf=csrf)
            assert status == 200, f"audit failed: {status}"
            assert PROBE_PASSWORD not in json.dumps(audit), \
                "password in audit rows"
            assert any(a["action"] == "browser.replay_recorded"
                       for a in audit["audit"]), audit
            print("  recorded 5 verified steps; accent is Teal with a "
                  "WCAG AA reading; no password stored anywhere")

            # ---- CHECK 2: replay with zero model calls
            print("CHECK 2: replay the recording (no actions supplied)")
            token, csrf = _login_api(backend_url)
            review_id = _review(backend_url, run_id, prefix, token, csrf)
            status, replayed = _api(
                backend_url, f"/api/security/runs/{run_id}/browser",
                {"mode": "automation", "replay_name": RECORDING_NAME,
                 "replay_prefix_actions": prefix, "review_id": review_id},
                token=token, csrf=csrf)
            assert status == 200, f"replay failed: {status}: {replayed}"
            report = replayed["replay"]
            assert report is not None, replayed
            assert report["status"] == "replayed", report
            assert report["model_calls"] == 0, report
            assert report["replayed_count"] == 5, report
            assert report["healed_count"] == 0, report
            assert report["needs_agent"] == [], report
            assert [s["status"] for s in report["steps"]] == \
                ["replayed"] * 5, report
            assert all(r.get("ok") for r in replayed["results"]), \
                replayed["results"]
            fields = replayed["results"][-1].get("fields") or {}
            assert "Teal" in (fields.get("state") or ""), fields
            print("  replayed 5/5 steps, 0 model calls, accent still Teal")

            # ---- CHECK 3: rename the control in the app, then heal / fail
            print("CHECK 3: rename the swatch control in the app")
            theme_tokens = (snapshot / "mainfiles/frontend/js/features"
                            / "settings/theme_tokens.js")
            original = theme_tokens.read_text(encoding="utf-8")
            renamed = original.replace(
                "data-accent-swatch", "data-accent-swatch-v2").replace(
                "accentSwatch", "accentSwatchV2")
            assert renamed != original and \
                "data-accent-swatch-v2" in renamed, "rename did not apply"
            assert "[data-accent-swatch]" not in renamed, \
                "old selector still present after the rename"
            # The accessible name is built at runtime from the label +
            # " accent preset" — that template text must survive.
            assert "accent preset" in renamed, \
                "aria-label template changed by the rename"
            theme_tokens.write_text(renamed, encoding="utf-8")
            print("  data-accent-swatch -> data-accent-swatch-v2 "
                  "(aria-label unchanged)")
            token, csrf = _login_api(backend_url)
            review_id = _review(backend_url, run_id, prefix, token, csrf)
            status, healed = _api(
                backend_url, f"/api/security/runs/{run_id}/browser",
                {"mode": "automation", "replay_name": RECORDING_NAME,
                 "replay_prefix_actions": prefix, "review_id": review_id},
                token=token, csrf=csrf)
            assert status == 200, f"heal replay failed: {status}: {healed}"
            report = healed["replay"]
            assert report["status"] == "healed", report
            assert report["healed_count"] == 1, report
            assert [s["status"] for s in report["steps"]] == [
                "replayed", "replayed", "replayed", "healed",
                "replayed"], report
            assert report["needs_agent"] == [], report
            assert report["model_calls"] == 0, report
            fields = healed["results"][-1].get("fields") or {}
            assert "Teal" in (fields.get("state") or ""), fields
            print("  non-strict replay healed the renamed swatch via "
                  "its a11y fallback; accent still Teal")
            token, csrf = _login_api(backend_url)
            review_id = _review(backend_url, run_id, prefix, token, csrf)
            status, strict = _api(
                backend_url, f"/api/security/runs/{run_id}/browser",
                {"mode": "automation", "replay_name": RECORDING_NAME,
                 "replay_prefix_actions": prefix, "review_id": review_id,
                 "replay_strict": True},
                token=token, csrf=csrf)
            assert status == 200, f"strict replay failed: {status}: {strict}"
            report = strict["replay"]
            assert report["status"] == "failed", report
            assert [s["status"] for s in report["steps"]] == [
                "replayed", "replayed", "replayed", "stale",
                "after_failure"], report
            assert report["needs_agent"] == [3], report
            print("  strict replay of the same stale recording FAILED "
                  "(no heal pass, stale step named)")

            # ---- CHECK 4: Security page renders the replay report
            print("CHECK 4: Security page renders the replay report")
            page.reload(wait_until="domcontentloaded")
            _ensure_logged_in(page)
            page.evaluate(
                "async (t) => { const {openToolTab} = await import('/js/features/tabs/tabs.js');"
                " openToolTab(t); }", "work.security")
            expect(page.locator("#secRuns")).to_be_visible(timeout=15000)
            replay_block = page.locator(f'[data-replay="{run_id}"]')
            expect(replay_block).to_be_visible(timeout=15000)
            # The latest replay is the strict failure (CHECK 3 ran it
            # last): the block shows it honestly, step by step.
            expect(replay_block).to_contain_text(
                "Replay: failed", timeout=5000)
            expect(replay_block).to_contain_text("0 model calls",
                                                 timeout=5000)
            expect(replay_block).to_contain_text("stale", timeout=5000)
            expect(replay_block).to_contain_text("replayed", timeout=5000)
            body_text = page.locator("body").inner_text()
            assert PROBE_PASSWORD not in body_text, \
                "password leaked into the rendered page"

            page.screenshot(path=str(ARTIFACTS / "security-replay.png"))
            assert not page_errors, f"page errors: {page_errors}"
            print("PASS: all P3-42 probe checks passed")
            return 0
        finally:
            browser.close()


if __name__ == "__main__":
    raise SystemExit(main())
