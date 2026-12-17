"""Standalone browser probe for P47-UI40.

Real Chromium, fresh scratch DB, mock provider, desktop + mobile.
Chat parity (truncated Continue, duration chip, stop feedback,
quiet actions), Models/Inspector/Home unseen states, 44px targets
at 360/390/430. Screenshots internal only; text-only reporting.

Run: .venv-linux/bin/python -u tests/e2e/probe_p47_ui40_mobile.py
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
ARTIFACTS = ROOT / "test-results" / "p47-ui40-probe"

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
  window.__inject = {};
  const json = (obj, status = 200) => new Response(JSON.stringify(obj),
    {status, headers: {'Content-Type': 'application/json'}});
  window.fetch = async (...args) => {
    const url = String(args[0]);
    const inj = window.__inject;
    if (url.includes('/providers') && !url.includes('/providers/status')) {
      if (inj.failProviders) return json({detail: 'Injected failure'}, 500);
      if (inj.fakeProviders) return json([
        {id: 'mock', label: 'Mock', state: 'local'}, null, {label: 'no id'}]);
      return orig(...args);
    }
    if (url.includes('/runs/live')) {
      if (inj.failRuns) return json({detail: 'Injected failure'}, 500);
      return json({runs: [{title: 'Probe run', state: 'running', kind: 'agent'}, null, 'junk']});
    }
    if (url.includes('/chats?limit=3')) {
      return json([null, {id: 'c1', title: 'Probe chat'}, 'junk', {title: 'no id'}]);
    }
    if (url.includes('/suggestions')) {
      return json({suggestions: [null, {id: 's1', title: 'Probe suggestion', detail: 'Do it'}]});
    }
    if (inj.truncateHistory && /\\/chats\\/[a-z0-9]+(\\?|$)/.test(url)) {
      const res = await orig(...args);
      const data = await res.clone().json().catch(() => null);
      const msgs = data && (data.messages || data.items);
      if (Array.isArray(msgs)) {
        const last = [...msgs].reverse().find((m) => m.role === 'assistant');
        if (last) {
          last.generation = {...(last.generation || {}), truncated: true};
          return json(data);
        }
      }
      return res;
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
             {"username": "p47uiprobe", "password": "Probe-Test-Password-123"})
        page.goto(frontend_url, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(1200)
        check("welcome screen still first",
              page.evaluate("() => !!document.querySelector('#authOverlay:not(.hidden)')"))
        page.get_by_role("button", name="Begin").click()
        page.wait_for_timeout(800)
        page.locator("#authUsername").fill("p47uiprobe")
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

        # --- Chat: two exchanges, duration chip, quiet actions ---
        for text in ("Hello Sangam", "Second question please"):
            page.locator("#messageInput").fill(text)
            page.locator("#sendBtn").click()
            page.wait_for_function(
                "() => !document.querySelector('#messages[data-generating]')"
                " && document.querySelectorAll('#messages .msg.assistant').length >= "
                + ("1" if text.startswith("Hello") else "2"),
                timeout=60000)
            page.wait_for_timeout(1200)
        chat = page.evaluate("""() => {
          const msgs = [...document.querySelectorAll('#messages > .msg')];
          const op = (el) => el ? getComputedStyle(el).opacity : null;
          return {
            count: msgs.length,
            actionsMode: document.querySelector('#messages').dataset.messageActions,
            firstActions: op(msgs[0]?.querySelector('.msg-actions')),
            lastActions: op(msgs.at(-1)?.querySelector('.msg-actions')),
            chip: document.querySelector('#messages .msg.assistant:last-of-type .thinking-label')?.textContent || '',
            reply: msgs.at(-1)?.textContent?.slice(0, 120) || '',
          };
        }""")
        check("chat replies with settled duration chip",
              chat["count"] >= 4 and re.search(r"(Done|Thought for) —? ?[\d.]+s", chat["chip"]) is not None,
              str(chat)[:240])
        check("message actions quiet: latest visible, earlier hidden until hover",
              chat["actionsMode"] == "latest" and chat["lastActions"] == "1"
              and chat["firstActions"] == "0", str(chat)[:200])

        # --- Truncated reply: label + Continue after history reload ---
        page.evaluate("() => { window.__inject.truncateHistory = true; }")
        page.evaluate("""() => {
          const item = document.querySelector('.chat-item, [data-chat-id]');
          item?.click();
        }""")
        page.wait_for_timeout(2500)
        trunc = page.evaluate("""() => ({
          label: document.querySelector('[data-test-id="msg-truncated"]')?.textContent || '',
          cont: !!document.querySelector('[data-test-id="continue-reply-btn"]'),
        })""")
        check("length-truncated reply labelled with Continue offered",
              "length limit" in trunc["label"] and trunc["cont"], str(trunc))
        page.evaluate("() => { window.__inject.truncateHistory = false; }")

        # --- Stop feedback: slow stream, click Stop, instant state ---
        page.route("**/api/chat/stream", lambda route: (
            page.wait_for_timeout(4000),
            route.fulfill(status=200, content_type="text/event-stream",
                          body="event: error\ndata: {\"message\": \"probe stop\"}\n\n")))
        page.locator("#messageInput").fill("Slow one")
        page.locator("#sendBtn").click()
        page.wait_for_timeout(700)
        pre = page.evaluate("""() => ({
          generating: !!document.querySelector('#messages[data-generating]'),
          stopVisible: !document.querySelector('#stopBtn')?.classList.contains('hidden'),
          input: document.querySelector('#messageInput')?.value,
        })""")
        print("MEASURE pre-stop", pre)
        # Capture synchronously: a fast abort unwinds and restores
        # the button within a frame or two — that is the point.
        stop = page.evaluate("""() => {
          document.querySelector('#stopBtn')?.click();
          return {
            label: document.querySelector('#stopBtn')?.getAttribute('aria-label'),
            disabled: document.querySelector('#stopBtn')?.disabled,
          };
        }""")
        check("stop gives immediate Stopping feedback",
              stop["label"] == "Stopping…" and stop["disabled"], str(stop))
        page.unroute("**/api/chat/stream")
        page.wait_for_timeout(4500)

        # --- Models: failed provider refresh keeps shown providers ---
        page.evaluate("() => { window.__inject.fakeProviders = true; }")
        page.evaluate("() => window.dispatchEvent(new Event('sangam:models-changed'))")
        page.wait_for_timeout(2000)
        page.evaluate("() => { window.__inject.failProviders = true; }")
        page.evaluate("() => window.dispatchEvent(new Event('sangam:models-changed'))")
        page.wait_for_timeout(2000)
        models = page.evaluate("""() => ({
          rows: document.querySelectorAll('#providerStatusList .provider-status-row').length,
          text: document.querySelector('#providerStatusList')?.textContent || '',
          pulse: document.querySelector('#connPulse')?.textContent || '',
        })""")
        check("failed provider refresh keeps shown providers labelled",
              "may be out of date" in models["pulse"]
              and "unavailable" not in models["pulse"],
              str(models)[:240])
        page.evaluate("() => { window.__inject.failProviders = false; }")

        # --- Inspector: live runs malformed + stale-keep ---
        page.evaluate("""async () => {
          const m = await import('/js/features/inspector/inspector.js');
          m.toggleInspector();
        }""")
        page.wait_for_timeout(1500)
        insp = page.evaluate(
            "() => document.querySelector('#inspectorLiveRuns')?.textContent || ''")
        check("inspector live runs render malformed rows plainly",
              "Probe run" in insp and "undefined" not in insp, insp[:200])
        page.evaluate("""async () => {
          window.__inject.failRuns = true;
          const m = await import('/js/features/inspector/inspector.js');
          m.toggleInspector(); m.toggleInspector();
        }""")
        page.wait_for_timeout(1500)
        insp2 = page.evaluate("""() => ({
          text: document.querySelector('#inspectorLiveRuns')?.textContent || '',
          stale: !!document.querySelector('[data-insp-runs-stale]'),
        })""")
        check("failed live-runs refresh keeps shown runs labelled",
              "Probe run" in insp2["text"] and insp2["stale"], str(insp2)[:220])
        page.evaluate("""async () => {
          window.__inject.failRuns = false;
          const m = await import('/js/features/inspector/inspector.js');
          m.toggleInspector();
        }""")

        # --- Home: malformed recent/suggestions do not stick ---
        page.evaluate("""async () => {
          const host = document.createElement('div');
          host.id = 'probeHome';
          document.body.appendChild(host);
          const m = await import('/js/features/home/home.js');
          await m.renderHome(host);
        }""")
        page.wait_for_timeout(2500)
        home = page.evaluate(
            "() => document.querySelector('#probeHome')?.textContent || ''")
        check("home malformed rows render, not stuck on Loading",
              "Probe chat" in home and "Probe suggestion" in home
              and "undefined" not in home, home[:240].replace("\n", " "))

        # --- Mobile widths: targets + overflow ---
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
            mpage.locator("#authUsername").fill("p47uiprobe")
            mpage.locator("#authPassword").fill("Probe-Test-Password-123")
            mpage.locator("#authSubmit").click()
            expect(mpage.locator("#authOverlay")).to_have_class(
                re.compile("hidden"), timeout=30000)
            mpage.wait_for_timeout(1800)
            mob = mpage.evaluate("""async () => {
              const host = document.createElement('div');
              host.id = 'probeHomeM';
              document.body.appendChild(host);
              const m = await import('/js/features/home/home.js');
              await m.renderHome(host);
              await new Promise((r) => setTimeout(r, 1200));
              const rows = [...host.querySelectorAll('.home-row')];
              return {
                overflow: document.documentElement.scrollWidth - innerWidth,
                rowHeights: rows.map((r) => Math.round(r.getBoundingClientRect().height)),
                composerH: document.querySelector('#composer')?.getBoundingClientRect().height,
                stripH: document.querySelector('#tabStrip').getBoundingClientRect().height,
              };
            }""")
            check(f"mobile {width}px: no overflow, home rows 44px, laws hold",
                  mob["overflow"] <= 1 and all(h >= 44 for h in mob["rowHeights"])
                  and mob["stripH"] <= 51,
                  str(mob))
            mctx.close()

        check("zero page errors", not page_errors, "; ".join(page_errors[:3]))
        browser.close()
    failed = [c for c in CHECKS if not c[1]]
    print(f"\n{len(CHECKS) - len(failed)}/{len(CHECKS)} PASS")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
