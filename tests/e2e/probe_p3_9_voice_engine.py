"""Standalone browser probe for batch P3-9 (local speech engine).

Drives the P3-9 surfaces end to end in the REAL browser against a
fresh scratch DB with the mock provider (no live keys, no user data):

1. isolated source snapshot + fresh sqlite DB + mock provider;
2. a stub local speech engine (stdlib HTTP server in this process)
   implementing the voice_engine.py contract — GET /health,
   POST /tts (canned WAV), POST /stt (canned text);
3. open Settings -> Voice & Output — the Engine section renders with
   the base-URL input, Test connection button and status line, and
   the status starts at "No local engine configured.";
4. Test connection against the stub reports reachable with the
   stub's own name/version; saving the URL persists it (GET
   /user/settings round-trips voiceEngineBaseUrl) and TTS through
   the saved engine returns the stub's canned WAV;
5. with the stub stopped, Test connection reports unreachable and
   GET /voice/engine reports reachable false — no crash, no fake
   success;
6. 0 page errors throughout.

Run:
    .venv-linux/bin/python -u tests/e2e/probe_p3_9_voice_engine.py
Screenshots + backend logs land in test-results/p3-9-probe/ (internal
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
from http.server import BaseHTTPRequestHandler, SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from cryptography.fernet import Fernet
from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
ARTIFACTS = ROOT / "test-results" / "p3-9-probe"

CANNED_WAV = b"RIFF\x24\x00\x00\x00WAVEfmt stub-audio-bytes"
CANNED_TEXT = "hello from stub"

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


class StubEngineHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *_args):
        pass

    def _send_json(self, payload, status=200):
        body = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path in ("/health", "/"):
            self._send_json({"name": "stub-voice", "version": "0.1-test"})
        elif self.path == "/voices":
            self._send_json({"voices": [{"id": "stub-voice-1", "name": "Stub Voice"}]})
        else:
            self._send_json({"detail": "not found"}, status=404)

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        self.rfile.read(length)
        if self.path == "/tts":
            self.send_response(200)
            self.send_header("Content-Type", "audio/wav")
            self.send_header("Content-Length", str(len(CANNED_WAV)))
            self.end_headers()
            self.wfile.write(CANNED_WAV)
        elif self.path == "/stt":
            self._send_json({"text": CANNED_TEXT})
        else:
            self._send_json({"detail": "not found"}, status=404)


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
        headers={
            "Content-Type": "application/json",
            **({"Authorization": f"Bearer {token}"} if token else {}),
        },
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
            cwd=self.cwd,
            env=self.env,
            stdout=self.log_handle,
            stderr=subprocess.STDOUT,
        )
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


def _ensure_logged_in(page):
    try:
        page.locator("#authUsername").wait_for(state="visible", timeout=3000)
    except Exception:  # noqa: BLE001 — no login form; session restoring
        page.wait_for_selector("#authOverlay.hidden", state="attached", timeout=30000)
        expect(page.locator("#messageInput")).to_be_visible(timeout=30000)
        return
    page.locator("#authUsername").fill("p39probe")
    page.locator("#authPassword").fill("Probe-Test-Password-123")
    page.locator("#authSubmit").click()
    expect(page.locator("#authOverlay")).to_have_class(re.compile("hidden"), timeout=30000)
    expect(page.locator("#messageInput")).to_be_visible(timeout=30000)


def api_get(page, path):
    return page.evaluate(
        "async (p) => { const {apiGet} = await import('/js/shared/http.js');"
        " return await (await apiGet(p)).json(); }",
        path,
    )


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
    raise AssertionError(
        f"timed out waiting for: {desc}" + (f" (last error: {last})" if last else "")
    )


def main() -> int:
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    stub_server = ThreadingHTTPServer(("127.0.0.1", 0), StubEngineHandler)
    threading.Thread(target=stub_server.serve_forever, daemon=True).start()
    stub_url = f"http://127.0.0.1:{stub_server.server_address[1]}"
    with tempfile.TemporaryDirectory(prefix="sangam-p39-") as temporary:
        snapshot = Path(temporary)
        paths = (
            subprocess.check_output(["git", "ls-files", "-z", "mainfiles"], cwd=ROOT)
            .decode()
            .split("\0")
        )
        new_paths = (
            subprocess.check_output(
                [
                    "git",
                    "ls-files",
                    "--others",
                    "--exclude-standard",
                    "-z",
                    "mainfiles/frontend/js",
                    "mainfiles/backend",
                ],
                cwd=ROOT,
            )
            .decode()
            .split("\0")
        )
        paths.extend(p for p in new_paths if p.endswith((".py", ".js")))
        for relative in filter(None, dict.fromkeys(paths)):
            source = ROOT / relative
            if source.is_file():
                dest = snapshot / relative
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, dest)
        frontend = ThreadingHTTPServer(
            ("127.0.0.1", 0),
            functools.partial(QuietHandler, directory=str(snapshot / "mainfiles/frontend")),
        )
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
        env = {
            k: v
            for k, v in os.environ.items()
            if k.upper()
            in {
                "PATH",
                "SYSTEMROOT",
                "WINDIR",
                "TEMP",
                "TMP",
                "USERPROFILE",
                "APPDATA",
                "LOCALAPPDATA",
                "HOME",
            }
        }
        env.update(
            TEST_MODE="1",
            SANGAM_MOCK_PROVIDER="1",
            PYTHONUNBUFFERED="1",
            PYTHONPATH=str(snapshot / "mainfiles"),
            MASTER_KEY=Fernet.generate_key().decode(),
            DATABASE_URL=f"sqlite+aiosqlite:///{snapshot.as_posix()}/probe.db",
            ALLOWED_ORIGINS=json.dumps([frontend_url, frontend_alias]),
            FEATURE_MCP="false",
            FEATURE_LEARNING="true",
            OLLAMA_AUTO_START="false",
            VOICE_TTS_ENGINE="none",
            VOICE_STT_ENGINE="none",
            IMAGE_GEN_ENGINE="none",
            WORKSPACE_ROOT=str(code_workspace),
        )
        backend = Backend(port, env, backend_cwd)
        try:
            backend.start("backend.log")
            return _probe(frontend_url, backend_url, stub_server, stub_url)
        finally:
            backend.stop()
            frontend.shutdown()
            frontend.server_close()
            stub_server.shutdown()
            stub_server.server_close()


def _probe(frontend_url, backend_url, stub_server, stub_url) -> int:
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            context = browser.new_context(
                viewport={"width": 1280, "height": 900}, service_workers="block"
            )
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
                f"{json.dumps(backend_url + '/api')});"
            )
            status, _ = _api(
                backend_url,
                "/api/auth/register",
                {"username": "p39probe", "password": "Probe-Test-Password-123"},
            )
            assert status in (200, 201), f"register failed: {status}"
            page.goto(frontend_url, wait_until="domcontentloaded", timeout=60000)
            _ensure_logged_in(page)

            # ---- Check 1: Engine section renders, no engine configured
            print("CHECK 1: Voice settings Engine section renders")
            page.evaluate(
                "async () => { const {openSettings} = await import('/js/features/settings/open.js');"
                " openSettings(); }"
            )
            page.locator("button[data-cat='voice_output']").click()
            url_input = page.locator("[data-voice-engine-url]")
            expect(url_input).to_be_visible(timeout=30000)
            status_line = page.locator("[data-voice-engine-status]")
            expect(status_line).to_be_visible(timeout=15000)
            expect(status_line).to_contain_text("No local engine configured.", timeout=30000)
            expect(page.locator("[data-voice-engine-test]")).to_be_visible(timeout=5000)
            print("  Engine section renders; status starts at no-engine")

            # ---- Check 2: Test connection against the stub -> reachable
            print("CHECK 2: Test connection reports the stub reachable")
            url_input.fill(stub_url)
            page.locator("[data-voice-engine-test]").click()
            expect(status_line).to_contain_text("Engine reachable", timeout=30000)
            expect(status_line).to_contain_text("stub-voice", timeout=5000)
            expect(status_line).to_contain_text("0.1-test", timeout=5000)
            print("  Test connection: Engine reachable — stub-voice 0.1-test")

            # ---- Check 3: saving persists; TTS goes through the engine
            print("CHECK 3: saved URL round-trips; TTS returns stub audio")
            # The input saves on change (blur fires it).
            url_input.blur()

            def _saved_url():
                return (
                    api_get(page, "/user/settings").get("settings", {}).get("voiceEngineBaseUrl")
                    or None
                )

            saved = wait_until("voiceEngineBaseUrl to persist", _saved_url, timeout=30)
            assert saved == stub_url, f"saved base URL: {saved!r}"
            engine = api_get(page, "/voice/engine")
            assert engine.get("reachable") is True, f"/voice/engine: {engine}"
            assert engine.get("source") == "settings", f"/voice/engine: {engine}"
            audio = page.evaluate(
                "async () => { const {apiFetch} = await import('/js/shared/http.js');"
                " const res = await apiFetch('/voice/tts', { method: 'POST',"
                " headers: { 'Content-Type': 'application/json' },"
                " body: JSON.stringify({ text: 'hello' }) });"
                " const buf = await res.arrayBuffer();"
                " return { bytes: buf.byteLength,"
                " head: String.fromCharCode(...new Uint8Array(buf.slice(0, 4))) }; }"
            )
            assert audio["bytes"] == len(CANNED_WAV), f"TTS audio: {audio}"
            assert audio["head"] == "RIFF", f"TTS audio head: {audio}"
            print(f"  settings round-trip OK; TTS returned {audio['bytes']} stub bytes (RIFF)")
            page.screenshot(path=str(ARTIFACTS / "voice-engine-reachable.png"))

            # ---- Check 4: stub down -> unreachable, honestly
            print("CHECK 4: stub down -> Test connection reports unreachable")
            stub_server.shutdown()
            stub_server.server_close()
            page.locator("[data-voice-engine-test]").click()
            expect(status_line).to_contain_text("Engine unreachable", timeout=30000)

            def _engine_down():
                engine = api_get(page, "/voice/engine")
                return engine if engine.get("reachable") is False else None

            engine_down = wait_until(
                "/voice/engine to report unreachable", _engine_down, timeout=30
            )
            assert engine_down.get("configured") is True, (
                f"engine still configured after stub stop: {engine_down}"
            )
            print("  Test connection: Engine unreachable; /voice/engine reachable=false")
            page.screenshot(path=str(ARTIFACTS / "voice-engine-unreachable.png"))

            assert not page_errors, f"page errors: {page_errors}"
            print("PASS: all P3-9 probe checks passed")
            return 0
        finally:
            browser.close()


if __name__ == "__main__":
    raise SystemExit(main())
