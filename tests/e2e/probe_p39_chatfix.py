"""Standalone browser probe for P39-CHATFIX.

Real Chromium, fresh scratch DB, mock provider, desktop + mobile.
Calm composer (More disclosure), plain model box, Auto chat answers,
failed send keeps the draft with a plain banner, background artwork
everywhere across tabs, history loads. Screenshots internal only.

Run: .venv-linux/bin/python -u tests/e2e/probe_p39_chatfix.py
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
ARTIFACTS = ROOT / "test-results" / "p39-chatfix-probe"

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
        headers={"Content-Type": "application/json",
                 **({"Authorization": f"Bearer {token}"} if token else {})},
        method=method or ("POST" if data is not None else "GET"))
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=30) as resp:
            return resp.status, json.loads(resp.read() or b"{}")
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read() or b"{}")


def main() -> int:
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="sangam-p39chat-") as temporary:
        snapshot = Path(temporary)
        paths = (subprocess.check_output(
            ["git", "ls-files", "-z", "mainfiles"], cwd=ROOT)
            .decode().split("\0"))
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
DATABASE_URL='sqlite+aiosqlite:///' + str(snapshot / 'probe.db'),
            ALLOWED_ORIGINS=json.dumps([frontend_url, frontend_alias]),
            FEATURE_MCP="false", OLLAMA_AUTO_START="false",
            VOICE_TTS_ENGINE="none", VOICE_STT_ENGINE="none",
            IMAGE_GEN_ENGINE="none")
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
        fail_chat = {"on": False}

        def route_handler(route):
            if fail_chat["on"] and "/api/chat/stream" in route.request.url:
                route.abort("connectionrefused")
            elif route.request.url.startswith((frontend_url + "/", backend_url + "/")):
                route.continue_()
            else:
                route.abort()

        page.route("**/*", route_handler)
        context.add_init_script(
            "if (window === window.top) localStorage.setItem("
            f"'sangam-api-base', {json.dumps(backend_url + '/api')});")
        _api(backend_url, "/api/auth/register",
             {"username": "p39chatprobe", "password": "Probe-Test-Password-123"})
        page.goto(frontend_url, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(1200)
        page.get_by_role("button", name="Begin").click()
        page.wait_for_timeout(800)
        page.locator("#authUsername").fill("p39chatprobe")
        page.locator("#authPassword").fill("Probe-Test-Password-123")
        page.locator("#authSubmit").click()
        expect(page.locator("#authOverlay")).to_have_class(
            re.compile("hidden"), timeout=30000)
        page.wait_for_timeout(2000)

        # History loads (no failure banner in sidebar).
        sidebar_text = page.evaluate(
            "() => document.querySelector('#sidebar')?.textContent || ''")
        check("chat history loads, no failure text",
              "could not load" not in sidebar_text.lower(), sidebar_text[:80])

        # Calm composer: compact, primary only, More collapsed.
        comp = page.evaluate("""() => {
          const vis = (el) => !!el && el.getBoundingClientRect().height > 0
            && getComputedStyle(el).visibility !== 'hidden';
          return {
            h: document.querySelector('#composer').getBoundingClientRect().height,
            moreHidden: document.querySelector('#composerMore').hidden,
            primary: ['#modelSelectorBtn', '#modeBtn', '#toolsBtn',
                      '#tuneBtn', '#composerMoreBtn']
              .map((s) => vis(document.querySelector(s))),
            secondaryVisible: ['#runsBtn', '#tokenCounter']
              .map((s) => vis(document.querySelector(s))),
          }; }""")
        check("composer compact (<150px) primary-only, More collapsed",
              comp["h"] < 150 and comp["moreHidden"]
              and all(comp["primary"]) and not any(comp["secondaryVisible"]),
              str(comp))
        page.locator("#composerMoreBtn").click()
        page.wait_for_timeout(300)
        opened = page.evaluate("""() => ({
          hidden: document.querySelector('#composerMore').hidden,
          expanded: document.querySelector('#composerMoreBtn')
            .getAttribute('aria-expanded'),
          runs: document.querySelector('#runsBtn')
            .getBoundingClientRect().height > 0 })""")
        check("More opens secondary controls", not opened["hidden"]
              and opened["expanded"] == "true" and opened["runs"], str(opened))
        page.locator('#composerMore input[data-chat-field="chatAnswerQuery"]').check()
        page.wait_for_timeout(200)
        dot = page.evaluate(
            "() => !document.querySelector('.composer-more-dot').hidden")
        check("active option inside More shows dot", dot)
        page.locator('#composerMore input[data-chat-field="chatAnswerQuery"]').uncheck()
        page.locator("#composerMoreBtn").click()
        page.wait_for_timeout(200)

        # Model box: plain rows, no 0 badge, no capability soup, search.
        page.locator("#modelSelectorBtn").click()
        page.wait_for_timeout(600)
        rows = page.evaluate("""() => [...document.querySelectorAll(
          '#modelList .model-option')].map((o) => o.textContent
            .replace(/\\s+/g, ' ').trim())""")
        check("model rows present", len(rows) >= 2, str(rows[:3]))
        check("no bare 0 badge / capability soup",
              not any(re.search(r'(^|\\s)0($|\\s)', r) for r in rows)
              and not any("Structured output" in r or "Tool calling" in r
                          for r in rows), str(rows[:3]))
        check("Auto plain line + local plain line",
              any("Fastest replies" in r for r in rows)
              and any("On this computer" in r for r in rows), str(rows[:6]))
        page.locator("#modelSearch").fill("thrifty")
        page.wait_for_timeout(400)
        filtered = page.evaluate(
            "() => [...document.querySelectorAll('#modelList .model-option')]"
            ".map((o) => o.textContent.replace(/\\s+/g, ' ').trim())")
        check("model search filters", len(filtered) == 1
              and "Thrifty" in filtered[0], str(filtered))
        page.locator("#modelSearch").fill("fast")
        page.wait_for_timeout(400)
        page.locator("#modelList .model-option").first.click()
        page.wait_for_timeout(400)
        model_name = page.evaluate(
            "() => document.querySelector('#modelSelectorBtn .model-name')"
            ".textContent")
        check("Auto · Fast selected", "Fast" in model_name, model_name)

        # Chat with Auto actually answers (mock local behind Auto).
        page.locator("#messageInput").fill("hi")
        page.locator("#sendBtn").click()
        page.wait_for_timeout(6000)
        chat_text = page.evaluate(
            "() => document.querySelector('#messages')?.textContent || ''")
        check("Auto chat answers", len(chat_text.strip()) > 10
              and "could not" not in chat_text.lower(), chat_text[:160])

        # Failed send: draft kept, plain banner.
        fail_chat["on"] = True
        page.locator("#messageInput").fill("keep these words")
        page.locator("#sendBtn").click()
        page.wait_for_timeout(4000)
        fail_chat["on"] = False
        draft = page.evaluate("() => document.querySelector('#messageInput').value")
        banner = page.evaluate(
            "() => document.querySelector('#errorState')?.textContent"
            ".replace(/\\s+/g, ' ').trim() || ''")
        check("failed send keeps draft", draft == "keep these words", repr(draft))
        check("error banner plain cause + next step",
              "could not" in banner.lower()
              and ("computer" in banner.lower() or "Settings" in banner),
              banner[:200])
        page.screenshot(path=str(ARTIFACTS / "desktop-chat.png"))

        # Background everywhere: layer + translucent sidebar/tool view.
        bg = page.evaluate("""() => {
          const before = getComputedStyle(document.body, '::before');
          const sidebar = getComputedStyle(document.querySelector('#sidebar'));
          return { scope: document.body.dataset.prefBackgroundScope,
            bg: document.body.dataset.prefChatBackground,
            image: before.backgroundImage.slice(0, 60),
            position: before.position, sidebarBg: sidebar.backgroundColor };
        }""")
        check("background layer everywhere by default",
              bg["scope"] == "everywhere" and bg["position"] == "fixed"
              and ("url(" in bg["image"] or "gradient" in bg["image"]),
              str(bg))
        check("sidebar translucent over artwork",
              "/ 0.84)" in bg["sidebarBg"] or bg["sidebarBg"].startswith("rgba"),
              bg["sidebarBg"])

        # Every tab: open via picker, no sideways overflow, layer stays.
        page.locator("#tabAdd").click()
        page.wait_for_timeout(600)
        tools = page.evaluate(
            "() => [...document.querySelectorAll('[data-tab-tool]')]"
            ".map((b) => b.dataset.tabTool)")
        page.keyboard.press("Escape")
        check("picker lists tabs", len(tools) >= 20, f"{len(tools)} tabs")
        bad = []
        for tool in tools:
            page.locator("#tabAdd").click()
            page.wait_for_timeout(250)
            clicked = page.evaluate(
                "(tool) => { const b = document.querySelector("
                "`[data-tab-tool=\"${tool}\"]`);"
                " if (!b) return false; b.click(); return true; }", tool)
            if not clicked:
                page.keyboard.press("Escape")
                continue
            page.wait_for_timeout(700)
            state = page.evaluate("""() => ({
              overflow: document.documentElement.scrollWidth
                > document.documentElement.clientWidth + 1,
              layer: getComputedStyle(document.body, '::before').position,
            })""")
            if state["overflow"] or state["layer"] != "fixed":
                bad.append((tool, state))
        check(f"all {len(tools)} tabs: artwork layer, no overflow",
              not bad, str(bad[:4]))

        # Dark theme keeps layer + readable surfaces.
        page.evaluate("() => { document.documentElement.dataset.theme = 'dark'; }")
        page.wait_for_timeout(400)
        dark = page.evaluate("""() => ({
          layer: getComputedStyle(document.body, '::before').position,
          sidebarBg: getComputedStyle(document.querySelector('#sidebar'))
            .backgroundColor })""")
        check("dark theme artwork layer stays", dark["layer"] == "fixed"
              and ("/ 0.84)" in dark["sidebarBg"]
                   or dark["sidebarBg"].startswith("rgba")), str(dark))
        page.evaluate("() => { document.documentElement.dataset.theme = 'light'; }")

        # Mobile: composer + picker fit, primary row calm.
        page.set_viewport_size({"width": 390, "height": 844})
        page.wait_for_timeout(800)
        # Back to chat tab.
        page.evaluate("""() => document.querySelector(
          '#tabStrip .tab')?.click()""")
        page.wait_for_timeout(800)
        mob = page.evaluate("""() => {
          const c = document.querySelector('#composer');
          return { h: c?.getBoundingClientRect().height,
            overflow: document.documentElement.scrollWidth
              > document.documentElement.clientWidth + 1,
            more: !!document.querySelector('#composerMoreBtn') };
        }""")
        check("mobile composer compact, no overflow",
              mob["h"] is not None and mob["h"] < 170
              and not mob["overflow"] and mob["more"], str(mob))
        page.screenshot(path=str(ARTIFACTS / "mobile.png"))

        check("no page errors", not page_errors, str(page_errors[:3]))
        browser.close()
    failed = [c for c in CHECKS if not c[1]]
    print(f"\n{len(CHECKS) - len(failed)}/{len(CHECKS)} checks passed")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
