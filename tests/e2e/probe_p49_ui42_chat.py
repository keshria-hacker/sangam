"""Standalone browser probe for P49-UI42.

Real Chromium, fresh scratch DB, mock provider, desktop + mobile.
Chat parity: copy without secure-context clipboard, copy format
setting, typed draft never replaced, dead Regenerate says why,
malformed message content, empty/over-cap audio attachments,
jump-button new-reply-below, 44px targets at 360/390/430.
Screenshots internal only; text-only reporting.

Run: .venv-linux/bin/python -u tests/e2e/probe_p49_ui42_chat.py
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
ARTIFACTS = ROOT / "test-results" / "p49-ui42-probe"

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

CHECKS: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    CHECKS.append((name, ok, detail))
    print(f"{'PASS' if ok else 'FAIL'} {name} {detail}")


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *_args):
        pass

    def copyfile(self, source, outputfile):
        with suppress(BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
            super().copyfile(source, outputfile)


def _api(backend_url, path, data=None, *, token=None, method=None):
    req = urllib.request.Request(
        backend_url + path,
        data=json.dumps(data).encode() if data is not None else None,
        headers={
            "Content-Type": "application/json",
            **({"Authorization": f"Bearer {token}"} if token else {}),
        },
        method=method or ("POST" if data is not None else "GET"),
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=30) as resp:
            return resp.status, json.loads(resp.read() or b"{}")
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read() or b"{}")


def main() -> int:
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="sangam-p49ui-") as temporary:
        snapshot = Path(temporary)
        paths = (subprocess.check_output(
            ["git", "ls-files", "-z", "mainfiles"], cwd=ROOT)
            .decode().split("\0"))
        new_paths = (subprocess.check_output(
            ["git", "ls-files", "--others", "--exclude-standard", "-z",
             "mainfiles/frontend/js", "mainfiles/backend"], cwd=ROOT)
            .decode().split("\0"))
        paths.extend(p for p in new_paths if p.endswith((".py", ".js")))
        for relative in filter(None, dict.fromkeys(paths)):
            source = ROOT / relative
            if source.is_file():
                dest = snapshot / relative
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, dest)
        frontend = ThreadingHTTPServer(
            ("127.0.0.1", 0),
            functools.partial(QuietHandler,
                              directory=str(snapshot / "mainfiles/frontend")))
        threading.Thread(target=frontend.serve_forever, daemon=True).start()
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        frontend_url = f"http://127.0.0.1:{frontend.server_port}"
        frontend_alias = f"http://localhost:{frontend.server_port}"
        backend_url = f"http://127.0.0.1:{port}"
        backend_cwd = snapshot / "backend-cwd"
        backend_cwd.mkdir()
        env = {k: v for k, v in os.environ.items()
               if k.upper() in {"PATH", "HOME", "TEMP", "TMP"}}
        env.update(
            TEST_MODE="1", SANGAM_MOCK_PROVIDER="1", PYTHONUNBUFFERED="1",
            PYTHONPATH=str(snapshot / "mainfiles"),
            MASTER_KEY=Fernet.generate_key().decode(),
            DATABASE_URL=f"sqlite+aiosqlite:///{snapshot}/probe.db",
            ALLOWED_ORIGINS=json.dumps([frontend_url, frontend_alias]),
            FEATURE_MCP="false", OLLAMA_AUTO_START="false",
            VOICE_TTS_ENGINE="none", VOICE_STT_ENGINE="none",
            IMAGE_GEN_ENGINE="none",
        )
        log_handle = (ARTIFACTS / "backend.log").open("w", encoding="utf-8")
        proc = subprocess.Popen(
            [sys.executable, "-u", "-c", BOOT.format(port=port)],
            cwd=backend_cwd, env=env, stdout=log_handle,
            stderr=subprocess.STDOUT)
        try:
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            deadline = time.monotonic() + 120
            while time.monotonic() < deadline:
                if proc.poll() is not None:
                    raise RuntimeError(f"backend exited {proc.returncode}")
                try:
                    with opener.open(backend_url + "/api/health", timeout=1) as resp:
                        if resp.status == 200:
                            break
                except (OSError, urllib.error.URLError):
                    time.sleep(0.5)
            else:
                raise RuntimeError("backend startup timed out")
            return _probe(frontend_url, backend_url)
        finally:
            if proc.poll() is None:
                proc.terminate()
                with suppress(subprocess.TimeoutExpired):
                    proc.wait(timeout=10)
            log_handle.close()
            frontend.shutdown()
            frontend.server_close()



def _probe(frontend_url, backend_url) -> int:
    page_errors: list[str] = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        context = browser.new_context(
            viewport={"width": 1280, "height": 900}, service_workers="block")
        page = context.new_page()
        page.on("pageerror", lambda exc: page_errors.append(str(exc)))
        page.route("**/*", lambda route: (
            route.continue_()
            if route.request.url.startswith((frontend_url + "/", backend_url + "/"))
            else route.abort()))
        context.add_init_script(
            "if (window === window.top) localStorage.setItem("
            f"'sangam-api-base', {json.dumps(backend_url + '/api')});")
        _api(backend_url, "/api/auth/register",
             {"username": "p49uiprobe", "password": "Probe-Test-Password-123"})
        page.goto(frontend_url, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(1200)
        check("welcome screen still first",
              page.evaluate("() => !!document.querySelector('#authOverlay:not(.hidden)')"))
        page.get_by_role("button", name="Begin").click()
        page.wait_for_timeout(800)
        page.locator("#authUsername").fill("p49uiprobe")
        page.locator("#authPassword").fill("Probe-Test-Password-123")
        page.locator("#authSubmit").click()
        expect(page.locator("#authOverlay")).to_have_class(
            re.compile("hidden"), timeout=30000)
        page.wait_for_timeout(2000)
        laws = page.evaluate("""() => ({
          stripH: document.querySelector('#tabStrip').getBoundingClientRect().height,
          stripBg: getComputedStyle(document.querySelector('#tabStrip')).backgroundColor,
          composerH: document.querySelector('#composer')?.getBoundingClientRect().height,
        })""")
        check("tab strip 43px + see-through default",
              abs(laws["stripH"] - 43) <= 1 and laws["stripBg"] in ("rgba(0, 0, 0, 0)", "transparent"),
              str(laws))
        check("compact composer default <150px (88px class)",
              laws["composerH"] is not None and laws["composerH"] < 150, str(laws["composerH"]))
        # --- Typed draft survives a suggestion card ---
        page.locator("#messageInput").fill("My precious draft")
        page.evaluate("""() => {
          document.querySelector('.suggestion-card')?.click();
        }""")
        page.wait_for_timeout(700)
        draft = page.evaluate("""() => ({
          value: document.querySelector('#messageInput').value,
          toast: document.body.textContent.includes('Your draft was kept'),
          msgs: document.querySelectorAll('#messages > .msg').length,
        })""")
        check("suggestion card keeps the typed draft",
              draft["value"] == "My precious draft" and draft["toast"]
              and draft["msgs"] == 0, str(draft))
        page.locator("#messageInput").fill("")

        # --- Two chat exchanges settle ---
        for text in ("Hello Sangam", "Second question"):
            page.locator("#messageInput").fill(text)
            page.locator("#sendBtn").click()
            page.wait_for_function(
                "() => !document.querySelector('#messages[data-generating]')",
                timeout=60000)
            page.wait_for_timeout(900)
        check("two chat replies settle",
              page.evaluate(
                  "() => document.querySelectorAll('#messages .msg.assistant').length") >= 2)

        # --- Dead Regenerate on an earlier reply says why ---
        page.evaluate("""() => {
          document.querySelectorAll('#messages .msg.assistant .regenerate-btn')[0]?.click();
        }""")
        page.wait_for_timeout(700)
        regen = page.evaluate("""() => ({
          toasts: document.querySelector('#toastContainer')?.textContent || '',
          assistants: document.querySelectorAll('#messages .msg.assistant').length,
          generating: !!document.querySelector('#messages[data-generating]'),
        })""")
        check("earlier Regenerate explains itself",
              "Only the latest reply can be regenerated" in regen["toasts"],
              str(regen)[:220])

        # --- Copy with no secure-context clipboard (LAN phone) ---
        copied = page.evaluate("""async () => {
          window.__copied = null;
          Object.defineProperty(navigator, 'clipboard',
            {value: undefined, configurable: true});
          document.execCommand = (cmd) => {
            if (cmd === 'copy') {
              const area = document.querySelector('textarea[readonly]');
              window.__copied = area ? area.value : null;
            }
            return true;
          };
          const btn = document.querySelector(
            '#messages .msg.assistant:last-of-type .copy-msg-btn');
          btn.click();
          await new Promise((r) => setTimeout(r, 600));
          return {copied: window.__copied,
            toast: document.body.textContent.includes('Message copied')};
        }""")
        check("copy works without navigator.clipboard",
              bool(copied["copied"]) and copied["toast"],
              str(copied)[:160])

        # --- Copy format setting: plain text as shown ---
        plain = page.evaluate("""async () => {
          const store = await import('/js/shared/settings_store.js');
          store.setSetting('copyMessageFormat', 'plain');
          window.__copied = null;
          document.querySelector(
            '#messages .msg.assistant:last-of-type .copy-msg-btn').click();
          await new Promise((r) => setTimeout(r, 600));
          const shown = document.querySelector(
            '#messages .msg.assistant:last-of-type article.assistant-response')
            .innerText.trim();
          store.setSetting('copyMessageFormat', 'markdown');
          return {copied: window.__copied, shown};
        }""")
        check("plain copy format copies what is shown",
              plain["copied"] == plain["shown"] and bool(plain["copied"]),
              str(plain)[:160])

        # --- Malformed message content does not crash render ---
        malformed = page.evaluate("""async () => {
          const m = await import('/js/features/chat/message_view.js');
          const render = m.createMessageRenderer({
            getMessages: () => [], getSelectedModel: () => null,
            getActiveChatId: () => null, getIsGenerating: () => false,
            regenerate: () => {}, continueResponse: () => {}});
          const node = render({role: 'assistant', content: null,
            interrupted: true, created_at: new Date().toISOString()});
          const node2 = render({role: 'user', content: 42,
            created_at: new Date().toISOString()});
          return {assistant: !!node.querySelector('.msg-actions'),
            user: !!node2.querySelector('.msg-actions')};
        }""")
        check("malformed message content renders",
              malformed["assistant"] and malformed["user"], str(malformed))

        # --- Empty + over-cap audio attachments are named ---
        attach = page.evaluate("""async () => {
          const drop = (files) => {
            const dt = new DataTransfer();
            for (const f of files) dt.items.add(f);
            document.querySelector('#composer').dispatchEvent(
              new DragEvent('drop', {bubbles: true, cancelable: true,
                dataTransfer: dt}));
          };
          drop([new File([], 'empty.txt', {type: 'text/plain'})]);
          await new Promise((r) => setTimeout(r, 700));
          const emptyToast = document.body.textContent.includes('Empty file skipped');
          drop(Array.from({length: 11}, (_, i) =>
            new File(['x'], 'a' + i + '.mp3', {type: 'audio/mpeg'})));
          await new Promise((r) => setTimeout(r, 900));
          return {emptyToast,
            audioToast: document.body.textContent.includes('Up to 10 audio'),
            chips: document.querySelectorAll('#fileChips .file-chip').length};
        }""")
        check("empty file and 11th audio are named, 10 chips kept",
              attach["emptyToast"] and attach["audioToast"]
              and attach["chips"] == 10, str(attach))

        # --- Jump button says new reply below ---
        jump = page.evaluate("""async () => {
          const m = await import('/js/features/chat/autoscroll.js');
          const host = document.createElement('div');
          host.innerHTML = '<div class="probe-scroll" style="height:200px;'
            + 'overflow:auto"><div style="height:2000px"></div></div>'
            + '<button class="probe-jump hidden"></button>';
          document.body.appendChild(host);
          const scroller = host.querySelector('.probe-scroll');
          const btn = host.querySelector('.probe-jump');
          const auto = m.createAutoscroll(
            {chatScroll: scroller, scrollBottomBtn: btn, welcomeScreen: null});
          scroller.scrollTop = 0;
          scroller.dispatchEvent(new Event('scroll'));
          await new Promise((r) => setTimeout(r, 200));
          auto.noteNewContent();
          const marked = 'newBelow' in btn.dataset
            && btn.getAttribute('aria-label').includes('New reply below');
          btn.click();
          await new Promise((r) => setTimeout(r, 200));
          const cleared = !('newBelow' in btn.dataset);
          auto.dispose();
          host.remove();
          return {marked, cleared};
        }""")
        check("jump button marks new reply below, clears on jump",
              jump["marked"] and jump["cleared"], str(jump))

        # --- Mobile widths: overflow, targets, form text ---
        for width in (360, 390, 430):
            mctx = browser.new_context(
                viewport={"width": width, "height": 844},
                has_touch=True, is_mobile=True, service_workers="block")
            mpage = mctx.new_page()
            mpage.on("pageerror", lambda exc: page_errors.append(str(exc)))
            mpage.route("**/*", lambda route: (
                route.continue_()
                if route.request.url.startswith((frontend_url + "/", backend_url + "/"))
                else route.abort()))
            mpage.add_init_script(
                "localStorage.setItem('sangam-api-base', "
                f"{json.dumps(backend_url + '/api')});")
            mpage.goto(frontend_url, wait_until="domcontentloaded", timeout=60000)
            mpage.wait_for_timeout(1000)
            mpage.get_by_role("button", name="Begin").click()
            mpage.wait_for_timeout(600)
            mpage.locator("#authUsername").fill("p49uiprobe")
            mpage.locator("#authPassword").fill("Probe-Test-Password-123")
            mpage.locator("#authSubmit").click()
            expect(mpage.locator("#authOverlay")).to_have_class(
                re.compile("hidden"), timeout=30000)
            mpage.wait_for_timeout(1800)
            mob = mpage.evaluate("""() => ({
              overflow: document.documentElement.scrollWidth - innerWidth,
              composerH: document.querySelector('#composer')?.getBoundingClientRect().height,
              stripH: document.querySelector('#tabStrip').getBoundingClientRect().height,
              inputFont: parseFloat(getComputedStyle(
                document.querySelector('#messageInput')).fontSize),
              sendH: document.querySelector('#sendBtn')?.getBoundingClientRect().height,
            })""")
            check(f"mobile {width}px: no overflow, 16px form text, laws hold",
                  mob["overflow"] <= 1 and mob["inputFont"] >= 16
                  and mob["stripH"] <= 51 and mob["sendH"] >= 44,
                  str(mob))
            mctx.close()

        check("zero page errors", not page_errors, "; ".join(page_errors[:3]))
        browser.close()
    failed = [c for c in CHECKS if not c[1]]
    print(f"\n{len(CHECKS) - len(failed)}/{len(CHECKS)} PASS")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
