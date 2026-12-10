"""Standalone browser probe for batch P3-28 (notebook source picker +
content transformations + provider auto-assign defaults; #31
open-notebook).

Drives the P3-28 features end to end in the REAL browser against a
fresh scratch DB with the mock provider (no live keys, no user data):

1. isolated source snapshot + fresh sqlite DB + mock provider;
2. two text files uploaded via the API and added as notebook sources;
3. CHECK 1 — source picker in a real chat: with both sources checked,
   a sent message's saved citations name both files; un-checking one
   source in the picker and sending again grounds the reply in the
   remaining source only;
4. CHECK 2 — one-click transform: in Knowledge > Notebooks, seed the
   built-in library and run "Summarise"; a note titled "Summarise"
   with non-empty content is saved;
5. CHECK 3 — auto-assign defaults: with a (deliberately invalid)
   linked key, the Settings provider row shows the Auto-assign button;
   clicking it fails the test honestly and assigns nothing (the
   role-defaults read stays 404);
6. 0 page errors.

Run:
    .venv-linux/bin/python -u tests/e2e/probe_p3_28_notebook_picker_transforms.py
Screenshots + backend logs land in test-results/p3-28-probe/ (internal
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
ARTIFACTS = ROOT / "test-results" / "p3-28-probe"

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

MARKER_A = "ZEBRA-ALPHA-1111"
MARKER_B = "GIRAFFE-BETA-2222"
TEXT_A = (f"The {MARKER_A} report describes zebras in the savanna. "
          "Zebras have stripes and graze at dawn.")
TEXT_B = (f"The {MARKER_B} report describes giraffes in the savanna. "
          "Giraffes have long necks and eat acacia leaves.")


def _api(backend_url, path, data=None, token=None, csrf=None, *, method=None):
    req = urllib.request.Request(
        backend_url + path,
        data=json.dumps(data).encode() if data is not None else None,
        headers={"Content-Type": "application/json",
                 **({"Authorization": f"Bearer {token}"} if token else {}),
                 **({"X-CSRF-Token": csrf} if csrf else {})},
        method=method,
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=30) as resp:
            return resp.status, json.loads(resp.read() or b"{}")
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read() or b"{}")


def _upload_text(backend_url, token, csrf, filename, text):
    boundary = "----p328-probe-boundary"
    body = (
        f"--{boundary}\r\n"
        'Content-Disposition: form-data; name="file"; '
        f'filename="{filename}"\r\n'
        "Content-Type: text/plain\r\n\r\n"
    ).encode() + text.encode() + f"\r\n--{boundary}--\r\n".encode()
    req = urllib.request.Request(
        backend_url + "/api/files", data=body, method="POST",
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}",
                 "Authorization": f"Bearer {token}",
                 "X-CSRF-Token": csrf},
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(req, timeout=60) as resp:
        payload = json.loads(resp.read() or b"{}")
    return payload["file_id"]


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
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="sangam-p328-") as temporary:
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
            CHROMA_DB_PATH=str(snapshot / "chroma"),
            ALLOWED_ORIGINS=json.dumps([frontend_url, frontend_alias]),
            FEATURE_MCP="false", FEATURE_LEARNING="true",
            OLLAMA_AUTO_START="false",
            VOICE_TTS_ENGINE="none", VOICE_STT_ENGINE="none",
            IMAGE_GEN_ENGINE="none",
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
    page.locator("#authUsername").fill("p328probe")
    page.locator("#authPassword").fill("Probe-Test-Password-123")
    page.locator("#authSubmit").click()
    expect(page.locator("#authOverlay")).to_have_class(
        re.compile("hidden"), timeout=30000)
    expect(page.locator("#messageInput")).to_be_visible(timeout=30000)


def _open_settings_models(page):
    page.locator("#tabAdd").click()
    page.locator('[data-tab-page="settings"]').click()
    page.wait_for_timeout(2000)
    page.locator('[data-cat="models"]').click()
    page.wait_for_timeout(2000)


def _open_knowledge_notebooks(page):
    page.locator("#tabAdd").click()
    page.locator('[data-tab-page="knowledge"]').click()
    page.wait_for_timeout(3000)
    page.get_by_role("tab", name="Notebooks").click()
    expect(page.locator("#nbList")).to_be_visible(timeout=20000)


def _browser_creds(page):
    """Live API credentials from the browser session itself: the
    access token in localStorage plus the CSRF cookie. A separate API
    login would rotate the session and invalidate the browser's own
    token (the P3-28 probe's first failure mode), so post-browser API
    checks must reuse the browser's credentials, not mint new ones."""
    token = page.evaluate("localStorage.getItem('sangam-access-token')")
    cookie = page.evaluate("document.cookie") or ""
    csrf = None
    for raw_part in cookie.split(";"):
        part = raw_part.strip()
        if part.startswith("sangam_csrf="):
            csrf = part.split("=", 1)[1]
    assert token, "no browser access token in localStorage"
    return token, csrf


def _latest_chat_citations(backend_url, page):
    token, csrf = _browser_creds(page)
    status, chats = _api(backend_url, "/api/chats", token=token, csrf=csrf)
    assert status == 200, f"list chats failed: {status} {chats}"
    assert chats, "no chats found after sending"
    chat_id = chats[0]["id"]
    status, detail = _api(backend_url, f"/api/chats/{chat_id}", token=token, csrf=csrf)
    assert status == 200, f"get chat failed: {status} {detail}"
    messages = detail.get("messages", [])
    assistants = [m for m in messages if m.get("role") == "assistant"]
    assert assistants, "no assistant message saved"
    citations = assistants[-1].get("citations") or []
    return " ".join(json.dumps(c) for c in citations)


def _send_chat(page, text):
    """Send a message and wait for its own reply. Non-vacuous: the
    assistant count must grow — matching the pre-existing reply text
    would pass without any send (the P3-28 probe's second failure)."""
    before = page.locator('[data-test-id="msg-assistant"]').count()
    page.locator("#messageInput").fill(text)
    assert page.locator("#sendBtn").is_enabled(), "send button is disabled"
    page.locator("#sendBtn").click()
    expect(page.locator('[data-test-id="msg-user"]').last).to_contain_text(text, timeout=30000)
    expect(page.locator('[data-test-id="msg-assistant"]')).to_have_count(before + 1, timeout=60000)
    expect(page.locator('[data-test-id="msg-assistant"]').last).to_contain_text(
        "canned mock-provider response", timeout=60000)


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
                "username": "p328probe", "password": "Probe-Test-Password-123"})
            assert status in (200, 201), f"register failed: {status} {auth}"
            token = auth["access_token"]
            csrf = auth["csrf_token"]

            # ---- Fixture: two files, one notebook, both sources full ----
            print("SETUP: uploading two files and building a notebook")
            file_a = _upload_text(backend_url, token, csrf, "alpha.txt", TEXT_A)
            file_b = _upload_text(backend_url, token, csrf, "beta.txt", TEXT_B)
            status, nb = _api(backend_url, "/api/notebooks",
                              {"name": "P328 Probe", "description": "d"},
                              token=token, csrf=csrf)
            assert status == 201, f"create notebook failed: {status} {nb}"
            nb_id = nb["id"]
            status, src_a = _api(backend_url, f"/api/notebooks/{nb_id}/sources",
                                 {"kind": "file", "ref": file_a, "context_mode": "full"},
                                 token=token, csrf=csrf)
            assert status == 201, f"add source A failed: {status} {src_a}"
            status, src_b = _api(backend_url, f"/api/notebooks/{nb_id}/sources",
                                 {"kind": "file", "ref": file_b, "context_mode": "full"},
                                 token=token, csrf=csrf)
            assert status == 201, f"add source B failed: {status} {src_b}"
            print(f"  notebook {nb_id}; sources {src_a['id']} / {src_b['id']}")

            page.goto(frontend_url, wait_until="domcontentloaded", timeout=60000)
            _ensure_logged_in(page, frontend_url)
            expect(page.locator("#sourcesBtn")).to_be_visible(timeout=30000)

            # ---- CHECK 1a: picker with both sources checked ----
            print("CHECK 1a: picker open, both sources checked, send")
            page.locator("#sourcesBtn").click()
            expect(page.locator("#notebookSourcePicker")).to_be_visible(timeout=10000)
            select = page.locator("#nbPickerSelect")
            expect(select).to_be_visible(timeout=10000)
            select.select_option(nb_id)
            boxes = page.locator("[data-nb-picker-source]")
            expect(boxes).to_have_count(2, timeout=20000)
            expect(boxes.nth(0)).to_be_checked()
            expect(boxes.nth(1)).to_be_checked()
            page.locator("#nbPickerDone").click()
            _send_chat(page, "What do the documents say about savanna animals?")
            cited = _latest_chat_citations(backend_url, page)
            assert "alpha.txt" in cited, f"both-checked turn must cite alpha.txt: {cited!r}"
            assert "beta.txt" in cited, f"both-checked turn must cite beta.txt: {cited!r}"
            print(f"  both-checked citations: {cited[:200]!r}")

            # ---- CHECK 1b: un-check source B in the picker, send again ----
            print("CHECK 1b: un-check source B, send again — grounding must change")
            page.locator("#sourcesBtn").click()
            expect(page.locator("#notebookSourcePicker")).to_be_visible(timeout=10000)
            page.locator(f'[data-nb-picker-source="{src_b["id"]}"]').uncheck()
            page.locator("#nbPickerDone").click()
            _send_chat(page, "What do the documents say about savanna animals?")
            cited = _latest_chat_citations(backend_url, page)
            assert "alpha.txt" in cited, f"excluded turn must still cite alpha.txt: {cited!r}"
            assert "beta.txt" not in cited, f"excluded turn must NOT cite beta.txt: {cited!r}"
            print(f"  excluded-B citations: {cited[:200]!r}")
            page.screenshot(path=str(ARTIFACTS / "source-picker.png"))

            # ---- CHECK 2: one-click built-in transform saves a note ----
            print("CHECK 2: seed built-in transforms and run Summarise")
            _open_knowledge_notebooks(page)
            page.locator(f'[data-nb-open="{nb_id}"]').click()
            expect(page.locator("#nbSeedLibraryBtn")).to_be_visible(timeout=20000)
            page.locator("#nbSeedLibraryBtn").click()
            expect(page.locator("#nbTransformLibrary")).to_contain_text(
                "Summarise", timeout=20000)
            run_buttons = page.locator("[data-nb-library-run]")
            expect(run_buttons.first).to_be_visible(timeout=10000)
            run_buttons.first.click()
            expect(page.locator("#toastContainer")).to_contain_text(
                "saved as a note", timeout=30000)
            token, csrf = _browser_creds(page)
            status, notes = _api(backend_url, f"/api/notebooks/{nb_id}/notes",
                                 token=token, csrf=csrf)
            assert status == 200, f"list notes failed: {status} {notes}"
            saved = [n for n in notes["notes"] if n["title"] == "Summarise"]
            assert saved, f"no Summarise note saved: {notes}"
            assert saved[0]["content"].strip(), "Summarise note must not be empty"
            print(f"  Summarise note saved ({len(saved[0]['content'])} chars)")
            page.screenshot(path=str(ARTIFACTS / "transform-library.png"))

            # ---- CHECK 3: auto-assign button, failing test assigns nothing ----
            print("CHECK 3: auto-assign with an invalid linked key assigns nothing")
            token, csrf = _browser_creds(page)
            status, linked = _api(
                backend_url, "/api/settings/providers/openai/key",
                {"api_key": "sk-probe-invalid-key"}, token=token, csrf=csrf,
                method="PUT")
            assert status == 200, f"link key failed: {status} {linked}"
            _open_settings_models(page)
            row = page.locator('div.provider-status-row[data-provider="openai"]')
            expect(row).to_be_visible(timeout=20000)
            assign_btn = row.locator(".auto-assign-btn")
            expect(assign_btn).to_be_visible(timeout=10000)
            assign_btn.click()
            expect(page.locator("#toastContainer")).to_contain_text(
                "auto-assign", timeout=30000)
            token, csrf = _browser_creds(page)
            status, _body = _api(
                backend_url, "/api/settings/providers/openai/role-defaults",
                token=token, csrf=csrf)
            assert status == 404, f"failed test must assign nothing, got: {status} {_body}"
            print("  role-defaults still 404 after failed test — nothing assigned")

            assert not page_errors, f"page errors: {page_errors}"
            print("PASS: all P3-28 probe checks passed")
            return 0
        finally:
            browser.close()


if __name__ == "__main__":
    raise SystemExit(main())
