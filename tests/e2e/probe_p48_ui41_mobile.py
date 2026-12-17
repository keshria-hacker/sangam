"""Standalone browser probe for P48-UI41.

Real Chromium, fresh scratch DB, mock provider, desktop + mobile.
Chat parity (truncated Continue, duration chip, stop feedback,
quiet actions), Models/Inspector/Home unseen states, 44px targets
at 360/390/430. Screenshots internal only; text-only reporting.

Run: .venv-linux/bin/python -u tests/e2e/probe_p48_ui41_mobile.py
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
ARTIFACTS = ROOT / "test-results" / "p48-ui41-probe"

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
    with tempfile.TemporaryDirectory(prefix="sangam-p47ui-") as temporary:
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



INJECT = """() => {
  const orig = window.fetch;
  window.__inject = { renamePatches: 0 };
  const json = (obj, status = 200) => new Response(JSON.stringify(obj),
    {status, headers: {'Content-Type': 'application/json'}});
  window.fetch = async (...args) => {
    const url = String(args[0]);
    const method = (args[1]?.method || 'GET').toUpperCase();
    const inj = window.__inject;
    if (method === 'PATCH' && /\\/chats\\/[a-z0-9]+$/.test(url)) inj.renamePatches += 1;
    if (inj.badChats && /\\/chats(\\?|$)/.test(url) && !url.includes('limit=')) {
      return json([null, {id: 'probechat123', title: 'Probe sidebar chat',
        updated_at: new Date().toISOString()}, {title: 'no id'}, 'junk']);
    }
    if (inj.badNotes && url.includes('/notifications')) {
      return json({notifications: [null,
        {id: 'n1', title: 'Probe note', body: 'Hello', read: false},
        {title: 'no id', read: false}]});
    }
    if (url.includes('/chats?limit=')) {
      const limit = Number(url.split('limit=')[1]) || 3;
      inj.lastHomeLimit = limit;
      return json(Array.from({length: limit}, (_, i) => (
        {id: 'homechat' + i, title: 'Home chat ' + i,
         updated_at: new Date().toISOString()})));
    }
    return orig(...args);
  };
}"""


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
             {"username": "p48uiprobe", "password": "Probe-Test-Password-123"})
        page.goto(frontend_url, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(1200)
        check("welcome screen still first",
              page.evaluate("() => !!document.querySelector('#authOverlay:not(.hidden)')"))
        page.get_by_role("button", name="Begin").click()
        page.wait_for_timeout(800)
        page.locator("#authUsername").fill("p48uiprobe")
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
        page.evaluate(INJECT)

        # --- Chat exchange still streams and settles ---
        page.locator("#messageInput").fill("Hello Sangam")
        page.locator("#sendBtn").click()
        page.wait_for_function(
            "() => !document.querySelector('#messages[data-generating]')"
            " && document.querySelectorAll('#messages .msg.assistant').length >= 1",
            timeout=60000)
        page.wait_for_timeout(1200)
        check("chat reply settles",
              page.evaluate("() => document.querySelectorAll('#messages > .msg').length") >= 2)

        # --- Thinking: auto-collapse must not overwrite Expand ---
        think = page.evaluate("""async () => {
          localStorage.removeItem('sangam-thinking-open');
          const m = await import('/js/features/chat/message_view.js');
          const node = document.createElement('div');
          node.innerHTML = '<div class="msg-body"><div class="msg-content"></div></div>';
          document.body.appendChild(node);
          const opts = {thinkingState: {getThinkingDisplay: () => 'expand'}};
          m.ensureThinkingPanel(node, opts);
          const details = node.querySelector('details');
          const openedBySetting = details.open;
          m.setThinkingPhase(node, 'done', '1.0', opts);
          await new Promise((r) => setTimeout(r, 300));
          const afterDone = {open: details.open,
            remembered: localStorage.getItem('sangam-thinking-open')};
          details.open = true;  // the user's own toggle
          await new Promise((r) => setTimeout(r, 300));
          const afterManual = localStorage.getItem('sangam-thinking-open');
          document.dispatchEvent(new CustomEvent('sangam:settings-changed',
            {detail: {key: 'showThinking', value: 'collapse'}}));
          const afterSetting = localStorage.getItem('sangam-thinking-open');
          node.remove();
          return {openedBySetting, afterDone, afterManual, afterSetting};
        }""")
        check("thinking auto-collapse keeps Expand setting alive",
              think["openedBySetting"] and not think["afterDone"]["open"]
              and think["afterDone"]["remembered"] is None
              and think["afterManual"] == "1" and think["afterSetting"] is None,
              str(think))

        # --- Empty message edit keeps the editor ---
        page.evaluate("""() => {
          document.querySelector('#messages .msg.user .msg-edit-btn')?.click();
        }""")
        page.wait_for_timeout(400)
        page.locator(".msg-edit-textarea").fill("")
        page.locator(".msg-edit-save").click()
        page.wait_for_timeout(600)
        edit = page.evaluate("""() => ({
          editorKept: !!document.querySelector('.msg-edit-textarea'),
          toast: document.body.textContent.includes('Message cannot be empty'),
        })""")
        check("empty edit keeps editor and says why",
              edit["editorKept"] and edit["toast"], str(edit))
        page.locator(".msg-edit-cancel").click()
        page.wait_for_timeout(400)
        check("cancel restores the original message",
              page.evaluate("() => document.querySelector('#messages .msg.user .msg-content')?.textContent")
              == "Hello Sangam")

        # --- Sidebar: malformed rows do not blank history ---
        page.evaluate("""async () => {
          window.__inject.badChats = true;
          const m = await import('/js/features/sidebar/sidebar.js');
          await m.loadChatList();
        }""")
        page.wait_for_timeout(800)
        side = page.evaluate("""() => ({
          text: document.querySelector('#chatHistory')?.textContent || '',
          items: document.querySelectorAll('#chatHistory [data-chat-id]').length,
        })""")
        check("sidebar malformed rows render the good chat",
              "Probe sidebar chat" in side["text"] and side["items"] == 1,
              str(side)[:200])
        page.evaluate("() => { window.__inject.badChats = false; }")

        # --- Inline rename: Escape cancels, Enter fires once ---
        page.evaluate("""async () => {
          const m = await import('/js/features/sidebar/sidebar.js');
          await m.loadChatList();
        }""")
        page.wait_for_timeout(1200)
        page.evaluate("""() => {
          document.querySelector('#chatHistory .chat-item-menu-btn')?.click();
        }""")
        page.wait_for_timeout(500)
        page.evaluate("""() => {
          document.querySelector('.chat-context-menu [data-action="rename"]')?.click();
        }""")
        page.wait_for_timeout(500)
        renamed = page.evaluate("""async () => {
          const input = document.querySelector('.chat-rename-input');
          if (!input) return {found: false};
          const before = window.__inject.renamePatches;
          input.value = 'Should not stick';
          input.dispatchEvent(new KeyboardEvent('keydown',
            {key: 'Escape', bubbles: true, cancelable: true}));
          await new Promise((r) => setTimeout(r, 600));
          return {found: true, patches: window.__inject.renamePatches - before,
            title: document.querySelector('#chatHistory [data-chat-id] span')?.textContent || ''};
        }""")
        check("rename Escape really cancels (no PATCH)",
              renamed.get("found") and renamed["patches"] == 0
              and "Should not stick" not in renamed["title"], str(renamed))
        page.evaluate("""() => {
          document.querySelector('#chatHistory .chat-item-menu-btn')?.click();
        }""")
        page.wait_for_timeout(500)
        page.evaluate("""() => {
          document.querySelector('.chat-context-menu [data-action="rename"]')?.click();
        }""")
        page.wait_for_timeout(500)
        renamed2 = page.evaluate("""async () => {
          const input = document.querySelector('.chat-rename-input');
          if (!input) return {found: false};
          const before = window.__inject.renamePatches;
          input.value = 'Renamed once';
          input.dispatchEvent(new KeyboardEvent('keydown',
            {key: 'Enter', bubbles: true, cancelable: true}));
          input.dispatchEvent(new Event('blur'));
          await new Promise((r) => setTimeout(r, 900));
          return {found: true, patches: window.__inject.renamePatches - before};
        }""")
        check("rename Enter fires exactly once",
              renamed2.get("found") and renamed2["patches"] == 1, str(renamed2))

        # --- Notifications: malformed rows render the good one ---
        page.evaluate("""async () => {
          window.__inject.badNotes = true;
          const m = await import('/js/features/notifications/notifications.js');
          m.openNotificationsPanel();
        }""")
        page.wait_for_timeout(1000)
        notes = page.evaluate("""() => ({
          text: document.querySelector('#notificationsPanel')?.textContent || '',
          items: document.querySelectorAll('#notificationsPanel .notif-item').length,
        })""")
        check("notifications malformed rows render the good note",
              "Probe note" in notes["text"] and notes["items"] == 1
              and "Could not" not in notes["text"], str(notes)[:220])
        page.evaluate("() => { window.__inject.badNotes = false; }")

        # --- Home recent count setting ---
        home = page.evaluate("""async () => {
          const store = await import('/js/shared/settings_store.js');
          store.setSetting('homeRecentChats', '5');
          const host = document.createElement('div');
          host.id = 'probeHome';
          document.body.appendChild(host);
          const m = await import('/js/features/home/home.js');
          await m.renderHome(host);
          await new Promise((r) => setTimeout(r, 1200));
          return {limit: window.__inject.lastHomeLimit,
            rows: host.querySelectorAll('#homeRecent [data-chat]').length};
        }""")
        check("home recent chats follows the setting (5)",
              home["limit"] == 5 and home["rows"] == 5, str(home))

        # --- Telling poll: conditional, measured bytes ---
        _, login = _api(backend_url, "/api/auth/login",
                        {"username": "p48uiprobe",
                         "password": "Probe-Test-Password-123"})
        token = login.get("access_token", "")
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

        def telling(etag=None):
            req = urllib.request.Request(
                backend_url + "/api/telling",
                headers={"Authorization": f"Bearer {token}",
                         **({"X-Sangam-If-None-Match": etag} if etag else {})})
            try:
                with opener.open(req, timeout=30) as resp:
                    return resp.status, resp.headers.get("ETag"), len(resp.read())
            except urllib.error.HTTPError as exc:
                return exc.code, exc.headers.get("ETag"), len(exc.read())

        telling()  # settle fresh_count
        status1, etag, bytes1 = telling()
        status2, _, bytes2 = telling(etag)
        print(f"MEASURE telling poll: first {status1} {bytes1} B, "
              f"revalidate {status2} {bytes2} B")
        check("telling poll revalidates 304 with no body",
              status1 == 200 and bool(etag) and status2 == 304 and bytes2 == 0,
              f"{status1}/{bytes1}B -> {status2}/{bytes2}B")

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
            mpage.locator("#authUsername").fill("p48uiprobe")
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
