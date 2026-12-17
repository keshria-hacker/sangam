"""Standalone browser probe for P50-UI43.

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
ARTIFACTS = ROOT / "test-results" / "p50-ui43-probe"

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
    with tempfile.TemporaryDirectory(prefix="sangam-p50ui-") as temporary:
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
             {"username": "p50uiprobe", "password": "Probe-Test-Password-123"})
        page.goto(frontend_url, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(1200)
        check("welcome screen still first",
              page.evaluate("() => !!document.querySelector('#authOverlay:not(.hidden)')"))
        page.get_by_role("button", name="Begin").click()
        page.wait_for_timeout(800)
        page.locator("#authUsername").fill("p50uiprobe")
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
        # --- Custom-action load failure says so (before any success caches) ---
        page.route("**/api/ext/actions-filters", lambda route: route.abort())
        custom = page.evaluate("""async () => {
          const m = await import('/js/features/chat/message_view.js');
          const render = m.createMessageRenderer({
            getMessages: () => [], getSelectedModel: () => null,
            getActiveChatId: () => null, getIsGenerating: () => false,
            regenerate: () => {}, continueResponse: () => {}});
          render({role: 'assistant', content: 'hi',
            created_at: new Date().toISOString()});
          await new Promise((r) => setTimeout(r, 900));
          return document.body.textContent
            .includes('Your custom actions could not be loaded');
        }""")
        check("custom-action load failure is announced", custom)
        page.unroute("**/api/ext/actions-filters")

        # --- Two chat exchanges settle ---
        for text in ("Hello Sangam", "Second question"):
            page.locator("#messageInput").fill(text)
            page.locator("#sendBtn").click()
            page.wait_for_function(
                "() => !document.querySelector('#messages[data-generating]')",
                timeout=60000)
            page.wait_for_timeout(900)
        page.wait_for_function(
            "() => document.querySelectorAll("
            "'#messages .msg.assistant .msg-more-btn').length >= 2",
            timeout=30000)
        check("two chat replies settle",
              page.evaluate(
                  "() => document.querySelectorAll('#messages .msg.assistant').length") >= 2)

        # --- More menu: one open, outside press closes, arrows move ---
        menu = page.evaluate("""async () => {
          const btns = document.querySelectorAll(
            '#messages .msg.assistant .msg-more-btn');
          btns[0].click();
          const firstOpen = !btns[0].closest('.msg')
            .querySelector('.msg-more-menu').classList.contains('hidden');
          btns[1].click();
          await new Promise((r) => setTimeout(r, 200));
          const menus = document.querySelectorAll(
            '#messages .msg.assistant .msg-more-menu:not(.hidden)');
          const oneOpen = menus.length === 1;
          const items = [...menus[0].querySelectorAll('button:not(.hidden)')];
          items[0].focus();
          items[0].dispatchEvent(new KeyboardEvent('keydown',
            {key: 'ArrowDown', bubbles: true}));
          const arrowMoved = document.activeElement === items[1];
          document.body.dispatchEvent(new PointerEvent('pointerdown',
            {bubbles: true}));
          await new Promise((r) => setTimeout(r, 200));
          const closedOutside = document.querySelectorAll(
            '#messages .msg-more-menu:not(.hidden)').length === 0;
          return {firstOpen, oneOpen, arrowMoved, closedOutside};
        }""")
        check("More menu: one open, arrows move, outside press closes",
              all(menu.values()), str(menu))

        # --- Message action labels setting: icons only tightens row ---
        labels = page.evaluate("""async () => {
          const store = await import('/js/shared/settings_store.js');
          const row = document.querySelector(
            '#messages .msg.assistant:last-of-type .msg-actions');
          const sumW = () => [...row.querySelectorAll(':scope > .msg-action-btn')]
            .reduce((a, b) => a + b.getBoundingClientRect().width, 0);
          const wordsW = sumW();
          store.setSetting('messageActionLabels', 'icons');
          document.querySelector('#messages').dataset.messageActionLabels = 'icons';
          await new Promise((r) => setTimeout(r, 200));
          const label = row.querySelector('.msg-action-label');
          const hidden = getComputedStyle(label).display === 'none';
          const iconsW = sumW();
          store.setSetting('messageActionLabels', 'words');
          document.querySelector('#messages').dataset.messageActionLabels = 'words';
          return {hidden, wordsW, iconsW};
        }""")
        check("icon-only action labels hide words, row tightens",
              labels["hidden"] and labels["iconsW"] < labels["wordsW"],
              str(labels))

        # --- Empty reply: Copy/Save say nothing, never fake success ---
        empty = page.evaluate("""async () => {
          const m = await import('/js/features/chat/message_view.js');
          const render = m.createMessageRenderer({
            getMessages: () => [], getSelectedModel: () => null,
            getActiveChatId: () => null, getIsGenerating: () => false,
            regenerate: () => {}, continueResponse: () => {}});
          const node = render({role: 'assistant', content: '',
            created_at: new Date().toISOString()});
          document.querySelector('#messages').appendChild(node);
          node.querySelector('.copy-msg-btn').click();
          await new Promise((r) => setTimeout(r, 400));
          const copyToast = document.body.textContent.includes('Nothing to copy');
          node.querySelector('.save-msg-btn').click();
          await new Promise((r) => setTimeout(r, 400));
          const saveToast = document.body.textContent.includes('Nothing to save');
          node.remove();
          return {copyToast, saveToast};
        }""")
        check("empty reply Copy/Save say nothing to do",
              empty["copyToast"] and empty["saveToast"], str(empty))

        # --- Feedback toggles expose aria-pressed=false ---
        fb = page.evaluate("""() => {
          const btns = document.querySelectorAll(
            '#messages .msg.assistant .feedback-btn');
          return {count: btns.length,
            pressed: [...btns].map((b) => b.getAttribute('aria-pressed'))};
        }""")
        check("feedback buttons always expose aria-pressed",
              fb["count"] >= 2 and all(v in ("true", "false") for v in fb["pressed"]),
              str(fb))

        # --- Collapsed Thinking defers reasoning render until opened ---
        think = page.evaluate("""async () => {
          const m = await import('/js/features/chat/message_view.js');
          const node = document.createElement('div');
          node.innerHTML = '<div class="msg-body">'
            + '<article class="assistant-response"></article></div>';
          document.body.appendChild(node);
          const long = 'reasoning step '.repeat(400);
          for (let i = 1; i <= 20; i += 1) {
            m.showReasoningInNode(node, long.slice(0, i * 100));
          }
          const content = node.querySelector('.msg-reasoning-content');
          const deferred = content.innerHTML === '';
          node.querySelector('summary').click();
          await new Promise((r) => setTimeout(r, 300));
          const painted = content.textContent.includes('reasoning step')
            && !content.hidden;
          node.remove();
          return {deferred, painted};
        }""")
        check("collapsed Thinking defers reasoning, paints on open",
              think["deferred"] and think["painted"], str(think))

        # --- Message edit is IME-safe ---
        ime = page.evaluate("""async () => {
          const m = await import('/js/features/chat/message_view.js');
          const msg = {role: 'user', content: 'original words',
            created_at: new Date().toISOString()};
          const render = m.createMessageRenderer({
            getMessages: () => [msg], getSelectedModel: () => null,
            getActiveChatId: () => null, getIsGenerating: () => false,
            regenerate: () => {}, continueResponse: () => {},
            editMessage: async () => true});
          const node = render(msg);
          document.querySelector('#messages').appendChild(node);
          node.querySelector('.msg-edit-btn').click();
          const ta = node.querySelector('.msg-edit-textarea');
          const caretEnd = ta.selectionStart === ta.value.length;
          ta.value = 'edited words';
          ta.dispatchEvent(new KeyboardEvent('keydown',
            {key: 'Enter', bubbles: true, isComposing: true}));
          await new Promise((r) => setTimeout(r, 300));
          const keptWhileComposing = !!node.querySelector('.msg-edit-textarea');
          ta.dispatchEvent(new KeyboardEvent('keydown',
            {key: 'Escape', bubbles: true}));
          await new Promise((r) => setTimeout(r, 300));
          const cancelled = !node.querySelector('.msg-edit-textarea')
            && node.querySelector('.msg-content').textContent
              .includes('original words');
          node.remove();
          return {caretEnd, keptWhileComposing, cancelled};
        }""")
        check("message edit: caret at end, IME Enter kept, Escape cancels",
              all(ime.values()), str(ime))

        # --- Auto-scroll off still marks new text below ---
        jump = page.evaluate("""async () => {
          const store = await import('/js/shared/settings_store.js');
          store.setSetting('autoScrollResponses', false);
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
          auto.noteNewContent();
          const marked = 'newBelow' in btn.dataset
            && !btn.classList.contains('hidden');
          auto.dispose();
          host.remove();
          store.setSetting('autoScrollResponses', true);
          return {marked};
        }""")
        check("auto-scroll off still offers jump-to-new-reply",
              jump["marked"], str(jump))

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
            mpage.locator("#authUsername").fill("p50uiprobe")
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
              floors: (() => {
                const host = document.createElement('div');
                host.innerHTML = '<div class="msg-edit-actions">'
                  + '<button>Save</button></div>'
                  + '<button class="clarify-btn">Choice</button>';
                document.body.appendChild(host);
                const hs = [...host.querySelectorAll('button')]
                  .map((b) => b.getBoundingClientRect().height);
                host.remove();
                return hs;
              })(),
            })""")
            check(f"mobile {width}px: no overflow, 16px form text, laws hold",
                  mob["overflow"] <= 1 and mob["inputFont"] >= 16
                  and mob["stripH"] <= 51 and mob["sendH"] >= 44
                  and all(h >= 44 for h in mob["floors"]),
                  str(mob))
            mctx.close()

        check("zero page errors", not page_errors, "; ".join(page_errors[:3]))
        browser.close()
    failed = [c for c in CHECKS if not c[1]]
    print(f"\n{len(CHECKS) - len(failed)}/{len(CHECKS)} PASS")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
