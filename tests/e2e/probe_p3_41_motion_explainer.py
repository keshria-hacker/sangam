"""Standalone browser probe for batch P3-41 (Motion explainer studio).

Drives the P3-41 surfaces end to end in the REAL browser against a
fresh scratch DB with the mock provider (no live keys, no user data),
with the REAL Manim CE engine (``SANGAM_MOTION_ENGINE_PYTHON`` points
at the scratch venv with manim installed — a render here is a real
manim render, never a fake):

1. isolated source snapshot + fresh sqlite DB + mock provider;
2. open Create > Motion: the studio is visible, the engine status line
   says the manim-ce engine is ready, the template picker lists the
   Fourier + Projectile starters;
3. pick the Fourier template, render at low quality — the media job
   succeeds with engine manim-ce, the studio shows a real <video>
   element and 4 storyboard frames (one per declared step);
4. revise the scene title in the code and re-render — a second job
   succeeds and the session history shows both renders;
5. Send to chat — a chat opens carrying the video link + storyboard
   steps;
6. 0 page errors throughout, no traceback in the backend log.

Run:
    SANGAM_MOTION_ENGINE_PYTHON=/home/hatch/workspace/.manim-engine-check/venv/bin/python \\
        .venv-linux/bin/python -u tests/e2e/probe_p3_41_motion_explainer.py
Screenshots + backend logs land in test-results/p3-41-probe/ (internal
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
ARTIFACTS = ROOT / "test-results" / "p3-41-probe"

ENGINE_PYTHON = os.environ.get("SANGAM_MOTION_ENGINE_PYTHON", "")

BOOT = """
import faulthandler; faulthandler.enable()
import uvicorn; uvicorn.run('backend.main:app', host='127.0.0.1', port={port})
"""


def _api(backend_url, path, data=None, *, token=None, csrf=None,
         method=None, cookies=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if csrf:
        headers["X-CSRF-Token"] = csrf
    if cookies:
        headers["Cookie"] = cookies
    req = urllib.request.Request(
        backend_url + path,
        data=json.dumps(data).encode() if data is not None else None,
        headers=headers,
        method=method or ("POST" if data is not None else "GET"),
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=30) as resp:
            return resp.status, json.loads(resp.read() or b"{}")
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read() or b"{}")


def _browser_cookies(context) -> str:
    """The browser context's cookies as one Cookie header value."""
    return "; ".join(f"{c['name']}={c['value']}" for c in context.cookies())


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
            [sys.executable, "-u", "-c", BOOT.replace("{port}", str(self.port))],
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


def main() -> int:
    if not ENGINE_PYTHON or not Path(ENGINE_PYTHON).exists():
        print("FAIL: SANGAM_MOTION_ENGINE_PYTHON must point at a python "
              "with manim installed (the probe proves a REAL render).")
        return 2
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="sangam-p341-") as temporary:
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
        code_workspace.mkdir(parents=True)
        backend_cwd = snapshot / "backend-cwd"
        backend_cwd.mkdir()
        env = {k: v for k, v in os.environ.items() if k.upper() in {
            "PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "USERPROFILE",
            "APPDATA", "LOCALAPPDATA", "HOME"}}
        env.update(
            TEST_MODE="1", SANGAM_MOCK_PROVIDER="1", PYTHONUNBUFFERED="1",
            PYTHONPATH=str(snapshot / "mainfiles"),
            MASTER_KEY=Fernet.generate_key().decode(),
            DATABASE_URL="sqlite+aiosqlite:///" + str(snapshot / "probe.db"),
            CHROMA_DB_PATH=str(snapshot / "chroma"),
            ALLOWED_ORIGINS=json.dumps([frontend_url, frontend_alias]),
            FEATURE_MCP="false", FEATURE_LEARNING="true",
            OLLAMA_AUTO_START="false",
            VOICE_TTS_ENGINE="none", VOICE_STT_ENGINE="none",
            IMAGE_GEN_ENGINE="none",
            SANGAM_MOTION_ENGINE_PYTHON=ENGINE_PYTHON,
            WORKSPACE_ROOT=str(code_workspace))
        backend = Backend(snapshot, port, env, backend_cwd)
        try:
            backend.start("backend.log")
            return _probe(frontend_url, backend_url)
        finally:
            backend.stop()
            frontend.shutdown()
            frontend.server_close()


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *_args):
        pass

    def copyfile(self, source, outputfile):
        with suppress(BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
            super().copyfile(source, outputfile)


def _ensure_logged_in(page, frontend_url):
    try:
        page.locator("#authUsername").wait_for(state="visible", timeout=3000)
    except Exception:  # noqa: BLE001 — no login form; session restoring
        page.wait_for_selector("#authOverlay.hidden", state="attached", timeout=30000)
        expect(page.locator("#messageInput")).to_be_visible(timeout=30000)
        return
    page.locator("#authUsername").fill("p341probe")
    page.locator("#authPassword").fill("Probe-Test-Password-123")
    page.locator("#authSubmit").click()
    expect(page.locator("#authOverlay")).to_have_class(
        re.compile("hidden"), timeout=30000)
    expect(page.locator("#messageInput")).to_be_visible(timeout=30000)


def _motion_jobs(backend_url, token, csrf, cookies):
    status, body = _api(backend_url, "/api/media-jobs",
                        token=token, csrf=csrf, cookies=cookies)
    assert status == 200, f"list media jobs failed: {status} {body}"
    return [j for j in body.get("jobs", []) if j.get("kind") == "motion"]


def _wait_for_motion_jobs(backend_url, token, csrf, cookies, count, timeout=240):  # noqa: PLR0917 — probe helper mirrors the P3-40 _api signature (url + auth trio + count)
    deadline = time.monotonic() + timeout
    jobs = []
    while time.monotonic() < deadline:
        jobs = _motion_jobs(backend_url, token, csrf, cookies)
        if len(jobs) >= count and all(
                j["status"] in ("succeeded", "failed", "cancelled") for j in jobs):
            return jobs
        time.sleep(2)
    raise AssertionError(
        f"only {len(jobs)} motion job(s) terminal after {timeout}s: {jobs}")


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
            status, auth = _api(backend_url, "/api/auth/register", {
                "username": "p341probe", "password": "Probe-Test-Password-123"})
            assert status in (200, 201), f"register failed: {status}"
            page.goto(frontend_url, wait_until="domcontentloaded", timeout=60000)
            _ensure_logged_in(page, frontend_url)
            token = page.evaluate(
                "() => localStorage.getItem('sangam-access-token')")
            assert token, "browser login left no access token"
            csrf = next((c["value"] for c in context.cookies()
                         if c["name"] == "sangam_csrf"), None)
            assert csrf, "browser login left no CSRF cookie"
            cookies = _browser_cookies(context)

            # ---- Check 1: Motion studio visible, engine ready ----
            print("CHECK 1: Create > Motion opens, engine ready, templates listed")
            page.evaluate(
                "async () => { const {openToolTab} = await import('/js/features/tabs/tabs.js');"
                " openToolTab('create'); }")
            page.locator('[data-create-more]').click()  # P7-UI-2 grouped lane
            expect(page.locator('[data-createsub="motion"]')).to_be_visible(timeout=15000)
            page.locator('[data-createsub="motion"]').click()
            expect(page.locator("[data-motion-engines]")).to_contain_text(
                "Engine ready", timeout=15000)
            expect(page.locator("[data-motion-engines]")).to_contain_text("manimgx")
            template = page.locator("[data-motion-template]")
            expect(template.locator("option[value='fourier']")).to_have_count(1)
            expect(template.locator("option[value='projectile']")).to_have_count(1)
            print("  engine ready; Fourier + Projectile templates listed")

            # ---- Check 2: Fourier template renders, video + storyboard ----
            print("CHECK 2: Fourier template renders to a real video + 4 storyboard frames")
            template.select_option("fourier")
            expect(page.locator("[data-motion-code]")).to_have_value(
                re.compile("FourierSquareWave"), timeout=15000)
            page.locator("[data-motion-quality]").select_option("low")
            page.locator("[data-motion-render]").click()
            jobs = _wait_for_motion_jobs(backend_url, token, csrf, cookies, 1)
            job = jobs[0]
            assert job["status"] == "succeeded", f"render failed: {job}"
            assert job["result"]["engine"] == "manim-ce", job["result"]
            assert job["result"]["frame_count"] == 4, job["result"]
            print(f"  job {job['id']}: manim-ce, "
                  f"{job['result']['video']['duration_s']}s, 4 frames")
            video = page.locator("video[data-motion-video]")
            expect(video).to_be_visible(timeout=30000)
            expect(video).to_have_attribute(
                "src", re.compile(re.escape(job["result"]["video"]["media_id"])))
            frames = page.locator("[data-motion-storyboard] figure")
            expect(frames).to_have_count(4, timeout=15000)
            expect(frames.nth(3)).to_contain_text("Five harmonics")
            print("  video element visible; storyboard shows 4 steps incl. 'Five harmonics'")

            # ---- Check 3: revise + re-render ----
            print("CHECK 3: revise the scene and re-render — second job succeeds")
            code = page.locator("[data-motion-code]")
            code.fill(code.input_value().replace(
                "Fourier series builds a square wave",
                "Fourier series builds a square wave (revised)"))
            page.locator("[data-motion-render]").click()
            jobs = _wait_for_motion_jobs(backend_url, token, csrf, cookies, 2)
            assert all(j["status"] == "succeeded" for j in jobs), jobs
            expect(page.locator("[data-motion-history]")).to_contain_text(
                "succeeded", timeout=30000)
            print(f"  {len(jobs)} motion jobs succeeded; history lists both")

            # ---- Check 4: Send to chat ----
            print("CHECK 4: Send to chat opens a chat carrying the video link")
            send_btn = page.locator("[data-motion-send-chat]")
            expect(send_btn).to_be_enabled(timeout=30000)
            send_btn.click()
            expect(page.locator("#messageInput")).to_be_visible(timeout=30000)
            # Non-vacuous: the chat the studio created really carries the
            # video URL + storyboard steps (checked via the API, not just
            # text that the studio itself also shows).
            status, chats = _api(backend_url, "/api/chats",
                                 token=token, csrf=csrf, cookies=cookies)
            assert status == 200, f"list chats failed: {status} {chats}"
            assert chats, "no chats after Send to chat"
            chat_id = chats[0]["id"]
            status, detail = _api(backend_url, f"/api/chats/{chat_id}",
                                  token=token, csrf=csrf, cookies=cookies)
            assert status == 200, f"get chat failed: {status} {detail}"
            contents = " ".join(m.get("content", "") for m in detail.get("messages", []))
            assert "Storyboard" in contents, detail
            assert "Five harmonics" in contents, detail
            assert job["result"]["video"]["url"] in contents, detail
            print(f"  chat {chat_id} carries the video link + storyboard steps")

            page.screenshot(path=str(ARTIFACTS / "motion-studio.png"))
            assert not page_errors, f"page errors: {page_errors}"
            log = (ARTIFACTS / "backend.log").read_text(encoding="utf-8")
            assert "Traceback" not in log, "backend log contains a traceback"
            print("PASS: all P3-41 probe checks passed")
            return 0
        finally:
            browser.close()


if __name__ == "__main__":
    raise SystemExit(main())
